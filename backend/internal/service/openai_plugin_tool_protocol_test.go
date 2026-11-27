package service

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/gin-gonic/gin"
	"github.com/stretchr/testify/require"
	"github.com/tidwall/gjson"
)

func TestPluginNativeToolsPreservesDeclarationsHistoryAndOrdering(t *testing.T) {
	raw := []byte(`{"model":"gpt-6-sol","instructions":"keep","tools":[{"type":"function","name":"python","parameters":{"type":"object","properties":{}}},{"type":"function","name":"python__sub2api"},{"type":"namespace","name":"shell","tools":[{"type":"custom","name":"execute"}]}],"tool_choice":{"type":"function","name":"python"},"input":[{"type":"additional_tools","tools":[{"type":"function","name":"python"}]},{"type":"function_call","id":"fc_item","call_id":"call_untouched","name":"python","arguments":"{\"name\":\"python\"}"},{"type":"function_call_output","call_id":"call_untouched","output":"python__sub2api"},{"type":"custom_tool_call","id":"custom_item","call_id":"long_native_call_identifier_that_is_longer_than_sixty_four_characters_123456","name":"execute","input":"hi"},{"type":"tool_search_call","call_id":"search_native","arguments":{"query":"python"}},{"type":"item_reference","id":"fc_item"}]}`)
	var body map[string]any
	require.NoError(t, json.Unmarshal(raw, &body))
	result := applyCodexOAuthTransformWithOptions(body, codexOAuthTransformOptions{IsCodexCLI: true, PluginNativeTools: true})
	require.NoError(t, result.Error, "Excel/Pi/Kilo must not be rejected for a Rust alias collision")
	require.Empty(t, result.ToolNameReverse)
	encoded, err := json.Marshal(body)
	require.NoError(t, err)
	for _, field := range []string{"tools", "tool_choice", "input"} {
		require.JSONEq(t, gjson.GetBytes(raw, field).Raw, gjson.GetBytes(encoded, field).Raw, field)
	}
	// The older host-owned path retains its existing protection.
	require.NoError(t, json.Unmarshal(raw, &body))
	require.Error(t, applyCodexOAuthTransform(body, true, false).Error)
}

func TestPluginNativeToolsKeepsLegacyConversionAndDoesNotDropMalformedTools(t *testing.T) {
	body := map[string]any{
		"model":         "gpt-6-sol",
		"functions":     []any{map[string]any{"name": "python", "parameters": map[string]any{"type": "object"}}},
		"function_call": map[string]any{"name": "python"},
	}
	result := applyCodexOAuthTransformWithOptions(body, codexOAuthTransformOptions{PluginNativeTools: true})
	require.NoError(t, result.Error)
	require.NotContains(t, body, "functions")
	require.Equal(t, "python", body["tools"].([]any)[0].(map[string]any)["name"])
	require.Equal(t, "python", body["tool_choice"].(map[string]any)["name"])
	invalid := map[string]any{"tools": []any{map[string]any{"type": "function"}}}
	normalizeCodexToolsWithPolicy(invalid, true)
	require.Len(t, invalid["tools"], 1, "do not silently drop a declared tool")
}

func TestPluginNativeToolsKeepsDeclarationIDsForPlugin(t *testing.T) {
	const declarationID = "at_019a503a-4123-7123-8123-123456789abc"
	for _, nativeTools := range []bool{false, true} {
		body := map[string]any{
			"model": "gpt-6-sol", "instructions": "keep",
			"input": []any{
				map[string]any{"type": "additional_tools", "id": declarationID, "tools": []any{map[string]any{"type": "function", "name": "check"}}},
				map[string]any{"type": "item_reference", "id": declarationID},
			},
		}
		result := applyCodexOAuthTransformWithOptions(body, codexOAuthTransformOptions{IsCodexCLI: true, PluginNativeTools: nativeTools})
		require.NoError(t, result.Error)
		input := body["input"].([]any)
		require.Len(t, input, 2)
		want := declarationID
		if !nativeTools {
			want = "at_019a503a412371238123123456789abc"
		}
		for _, item := range input {
			require.Equal(t, want, item.(map[string]any)["id"], "host normalization must respect the negotiated plugin boundary")
		}
	}
}

func TestPluginNativeToolsNegotiationAndHotReplacement(t *testing.T) {
	gin.SetMode(gin.TestMode)
	c, _ := gin.CreateTestContext(httptest.NewRecorder())
	account := &Account{ID: 1, Platform: PlatformOpenAI, Type: AccountTypeOAuth}
	manager := &PluginManager{}
	service := &OpenAIGatewayService{pluginManager: manager}
	require.False(t, service.stagePluginNativeTools(c, account))
	manager.route.Store(&pluginRoute{rolloutPercent: 100, runtime: &pluginRuntime{}})
	require.False(t, service.stagePluginNativeTools(c, account), "older plugins keep host transformations")
	manager.route.Store(&pluginRoute{rolloutPercent: 100, runtime: &pluginRuntime{nativeTools: true}})
	require.True(t, service.stagePluginNativeTools(c, account))
	ctx := attachPluginNativeTools(context.Background(), c, account)
	require.Same(t, c, pluginNativeToolsContext(ctx))
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, "https://chatgpt.com/backend-api/codex/responses", nil)
	require.NoError(t, err)
	manager.route.Store(&pluginRoute{rolloutPercent: 100, runtime: &pluginRuntime{}})
	response, handled, err := manager.RoundTripOpenAIOAuth(ctx, request, "", account)
	require.Error(t, err)
	require.True(t, handled)
	require.Nil(t, response)
	manager.route.Store(nil)
	_, handled, err = manager.RoundTripOpenAIOAuth(ctx, request, "", account)
	require.Error(t, err)
	require.True(t, handled, "never fall back to raw Codex after skipping host aliasing")
	require.False(t, service.stagePluginNativeTools(c, account), "reset the staged flag on a new attempt")
}

func TestPluginNativeToolsResponseRestorationAndPrivateHeaders(t *testing.T) {
	gin.SetMode(gin.TestMode)
	c, _ := gin.CreateTestContext(httptest.NewRecorder())
	response := &http.Response{Header: make(http.Header)}
	response.Header.Set(pluginToolAliasesHeader, `{"python__sub2api":"Python"}`)
	require.NoError(t, consumePluginToolAliases(c, response))
	require.Empty(t, response.Header.Get(pluginToolAliasesHeader))
	event := []byte(`{"type":"response.output_item.added","item":{"type":"function_call","name":"python__sub2api","call_id":"call_native","arguments":"python__sub2api"}}`)
	restored := restoreCodexToolNamesFromSSEContext(c, event, "response.output_item.added")
	require.Equal(t, "Python", gjson.GetBytes(restored, "item.name").String())
	require.Equal(t, "python__sub2api", gjson.GetBytes(restored, "item.arguments").String())
	require.Equal(t, "call_native", gjson.GetBytes(restored, "item.call_id").String())
	for _, raw := range []string{`{"python__sub2api":"execute"}`, `{"other":"python"}`, "invalid"} {
		response.Header.Set(pluginToolAliasesHeader, raw)
		err := consumePluginToolAliases(c, response)
		var transportErr *PluginTransportError
		require.ErrorAs(t, err, &transportErr)
		require.True(t, transportErr.RequestSent, "an invalid response mapping must not trigger inference replay")
		service := &OpenAIGatewayService{}
		account := &Account{ID: 1, Platform: PlatformOpenAI, Type: AccountTypeOAuth}
		require.Same(t, err, service.handleOpenAIUpstreamTransportError(context.Background(), c, account, err, false))
		require.Empty(t, response.Header.Get(pluginToolAliasesHeader))
	}
}
