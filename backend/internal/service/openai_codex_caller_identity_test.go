package service

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/gin-gonic/gin"
	"github.com/google/uuid"
	"github.com/stretchr/testify/require"
	"github.com/tidwall/gjson"
)

// These are the host request builders used before the plugin chooses its Rust,
// Excel, Pi or Kilo egress. Identity must not depend on that later route choice.
func TestCodexCallerIdentityAcrossAccountsAndTransports(t *testing.T) {
	gin.SetMode(gin.TestMode)
	const raw = "019a503a-4123-7123-8123-123456789abc"
	accounts := []*Account{
		{ID: 11, Platform: PlatformOpenAI, Type: AccountTypeOAuth, Credentials: map[string]any{"chatgpt_account_id": "workspace-a"}},
		{ID: 19, Platform: PlatformOpenAI, Type: AccountTypeOAuth, Credentials: map[string]any{"chatgpt_account_id": "workspace-b"}},
		{ID: 20, Platform: PlatformOpenAI, Type: AccountTypeOAuth},
		{ID: 21, Platform: PlatformOpenAI, Type: AccountTypeSetupToken, Credentials: map[string]any{"access_token": "rotating-token"}},
	}
	service := &OpenAIGatewayService{}
	for _, account := range accounts {
		for _, withMetadata := range []bool{false, true} {
			for _, withHeaders := range []bool{false, true} {
				input := map[string]any{
					"model": "gpt-5.6-codex", "stream": true, "prompt_cache_key": raw,
					"instructions": "unchanged instructions", "input": "unchanged prefix",
				}
				if withMetadata {
					input["client_metadata"] = map[string]any{"session_id": raw, "thread_id": "thread-1", "turn_id": "turn-1"}
				}
				original, err := json.Marshal(input)
				require.NoError(t, err)
				body, _, err := applyCodexAccountIdentityClientMetadataRaw(original, account, 77, "")
				require.NoError(t, err)
				applyCodexAccountIdentityClientMetadataMap(input, account, 77, "")
				mapped, err := json.Marshal(input)
				require.NoError(t, err)
				require.JSONEq(t, string(mapped), string(body), "raw and decoded paths must agree")
				want := isolateOpenAIUpstreamSessionID(77, accounts[0], raw)
				_, err = uuid.Parse(want)
				require.NoError(t, err)
				require.Equal(t, want, gjson.GetBytes(body, "prompt_cache_key").String())
				require.Equal(t, "unchanged prefix", gjson.GetBytes(body, "input").String())
				require.Equal(t, "unchanged instructions", gjson.GetBytes(body, "instructions").String())
				if withMetadata {
					require.Equal(t, want, gjson.GetBytes(body, "client_metadata.session_id").String())
				}
				c, _ := gin.CreateTestContext(httptest.NewRecorder())
				c.Request = httptest.NewRequest(http.MethodPost, "/v1/responses", nil)
				c.Set("api_key", &APIKey{ID: 77})
				if withHeaders {
					c.Request.Header.Set("session-id", raw)
					c.Request.Header.Set("session_id", raw)
				}
				req, err := service.buildUpstreamRequest(context.Background(), c, account, body, "test-token", true, raw, true)
				require.NoError(t, err)
				require.Equal(t, want, req.Header.Get("session_id"))
				require.Equal(t, "Bearer test-token", req.Header.Get("Authorization"))
				require.NotEmpty(t, req.Header.Get("User-Agent"), "forced Codex identity remains enabled")
				if withHeaders {
					require.Equal(t, want, req.Header.Get("session-id"))
				}
				c.Set(codexPassthroughClientCacheKey, raw)
				passthrough, err := service.buildUpstreamRequestOpenAIPassthrough(context.Background(), c, account, body, "test-token")
				require.NoError(t, err)
				require.Equal(t, want, passthrough.Header.Get("session_id"), "passthrough must not hash the mapped body key twice")
				headers, _, err := service.buildOpenAIWSHeaders(context.Background(), c, account, "test-token",
					OpenAIWSProtocolDecision{Transport: OpenAIUpstreamTransportResponsesWebsocketV2}, true, "", "", raw, "", "")
				require.NoError(t, err)
				require.Equal(t, want, headers.Get("session_id"))
			}
		}
	}
}

func TestCodexCallerIdentitySeparatesCallersAndExplicitKeys(t *testing.T) {
	account := &Account{Platform: PlatformOpenAI, Type: AccountTypeOAuth, Credentials: map[string]any{"chatgpt_account_id": "a"}}
	for _, kind := range []string{"session", "prompt-cache", "thread", "turn", "window", "request"} {
		require.NotEqual(t, scopeCodexAccountIdentityValue(account, 1, kind, "same"), scopeCodexAccountIdentityValue(account, 2, kind, "same"))
		require.NotEqual(t, scopeCodexAccountIdentityValue(account, 1, kind, "first"), scopeCodexAccountIdentityValue(account, 1, kind, "second"))
	}
	body := map[string]any{"prompt_cache_key": "explicit-key", "client_metadata": map[string]any{"session_id": "different-session"}}
	applyCodexAccountIdentityClientMetadataMap(body, account, 1, "")
	require.NotEqual(t, body["prompt_cache_key"], body["client_metadata"].(map[string]any)["session_id"], "do not collapse intentionally distinct client values")
	require.Equal(t, isolateOpenAIUpstreamSessionID(1, account, "explicit-key"), body["prompt_cache_key"])
	for _, raw := range []string{"", "  "} {
		require.Empty(t, isolateOpenAIUpstreamSessionID(1, account, raw))
	}
	apiKeyAccount := &Account{Platform: PlatformOpenAI, Type: AccountTypeAPIKey}
	original := []byte(`{"prompt_cache_key":"raw","client_metadata":{"session_id":"raw"}}`)
	next, changed, err := applyCodexAccountIdentityClientMetadataRaw(original, apiKeyAccount, 1, "")
	require.NoError(t, err)
	require.False(t, changed)
	require.Equal(t, original, next, "API-key upstream behavior is unchanged")
}

func TestCodexCallerExplicitSessionIsNotReplacedByDifferentCacheKey(t *testing.T) {
	gin.SetMode(gin.TestMode)
	for _, rawKey := range []string{"distinct-cache-key", ""} {
		var previous http.Header
		for _, workspace := range []string{"account-a", "account-b"} {
			account := &Account{Platform: PlatformOpenAI, Type: AccountTypeOAuth, Credentials: map[string]any{"chatgpt_account_id": workspace}}
			c, _ := gin.CreateTestContext(httptest.NewRecorder())
			c.Request = httptest.NewRequest(http.MethodPost, "/v1/responses", nil)
			c.Set("api_key", &APIKey{ID: 77})
			c.Request.Header.Set("session-id", "explicit-session")
			c.Request.Header.Set("conversation_id", "explicit-conversation")
			body, err := json.Marshal(map[string]any{"model": "gpt-5.6-codex", "prompt_cache_key": rawKey})
			require.NoError(t, err)
			body, _, err = applyCodexAccountIdentityClientMetadataRaw(body, account, 77, "explicit-session")
			require.NoError(t, err)
			service := &OpenAIGatewayService{}
			req, err := service.buildUpstreamRequest(context.Background(), c, account, body, "token", true, rawKey, true)
			require.NoError(t, err)
			c.Set(codexPassthroughClientCacheKey, rawKey)
			passthrough, err := service.buildUpstreamRequestOpenAIPassthrough(context.Background(), c, account, body, "token")
			require.NoError(t, err)
			for _, name := range []string{"session_id", "session-id", "conversation_id"} {
				require.NotEmpty(t, req.Header.Get(name))
				require.Equal(t, req.Header.Get(name), passthrough.Header.Get(name))
				if previous != nil {
					require.Equal(t, previous.Get(name), req.Header.Get(name))
				}
			}
			require.Equal(t, isolateOpenAIUpstreamSessionID(77, account, "explicit-session"), req.Header.Get("session_id"))
			require.NotEqual(t, req.Header.Get("session_id"), gjson.GetBytes(body, "prompt_cache_key").String())
			previous = req.Header
		}
	}
}

func TestCodexCallerForkKeepsParentCacheAcrossAccountFailover(t *testing.T) {
	gin.SetMode(gin.TestMode)
	const parentSession = "parent-session"
	var parentKey, forkSession string
	for _, workspace := range []string{"workspace-a", "workspace-b", ""} {
		account := &Account{Platform: PlatformOpenAI, Type: AccountTypeOAuth, Credentials: map[string]any{"chatgpt_account_id": workspace}}
		for _, session := range []string{parentSession, "fork-session"} {
			body := map[string]any{
				"model": "gpt-5.6-codex", "prompt_cache_key": parentSession,
				"client_metadata": map[string]any{"session_id": session},
			}
			raw, err := json.Marshal(body)
			require.NoError(t, err)
			projected, _, err := applyCodexAccountIdentityClientMetadataRaw(raw, account, 77, parentSession)
			require.NoError(t, err)
			applyCodexAccountIdentityClientMetadataMap(body, account, 77, parentSession)
			mapped, err := json.Marshal(body)
			require.NoError(t, err)
			require.JSONEq(t, string(projected), string(mapped))
			key := gjson.GetBytes(projected, "prompt_cache_key").String()
			if parentKey == "" {
				parentKey = key
			}
			require.Equal(t, parentKey, key, "fork and account failover must both preserve the parent's cache key")
			c, _ := gin.CreateTestContext(httptest.NewRecorder())
			c.Request = httptest.NewRequest(http.MethodPost, "/v1/responses", nil)
			c.Request.Header.Set("session-id", parentSession)
			c.Set("api_key", &APIKey{ID: 77})
			req, err := (&OpenAIGatewayService{}).buildUpstreamRequest(context.Background(), c, account, projected, "token", true, parentSession, true)
			require.NoError(t, err)
			require.Equal(t, parentKey, req.Header.Get("session_id"))
			bodySession := gjson.GetBytes(projected, "client_metadata.session_id").String()
			if session == parentSession {
				require.Equal(t, parentKey, bodySession)
			} else {
				require.NotEqual(t, parentKey, bodySession, "the fork must keep its own identity")
				if forkSession == "" {
					forkSession = bodySession
				}
				require.Equal(t, forkSession, bodySession)
			}
		}
	}
}
