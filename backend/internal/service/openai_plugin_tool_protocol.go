package service

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"

	"github.com/gin-gonic/gin"
)

const pluginNativeToolsCapability = "openai.oauth.native_tools.v1"
const pluginNativeToolsStage = "openai_plugin_native_tools"
const pluginNativeToolsHeader = "X-Sub2api-Tool-Protocol"
const pluginToolAliasesHeader = "X-Sub2api-Tool-Aliases"

type pluginNativeToolsContextKey struct{}

// Capability is negotiated with the running binary, not inferred from a route
// name or version. Older plugins keep the existing host compatibility path.
func (s *OpenAIGatewayService) stagePluginNativeTools(c *gin.Context, account *Account) bool {
	enabled := false
	if s.pluginManager.ShouldRouteOpenAIOAuth(account) {
		route := s.pluginManager.route.Load()
		enabled = route != nil && route.runtime != nil && route.runtime.nativeTools
	}
	c.Set(pluginNativeToolsStage, enabled)
	return enabled
}

func attachPluginNativeTools(ctx context.Context, c *gin.Context, account *Account) context.Context {
	if c != nil && c.GetBool(pluginNativeToolsStage) && account != nil && account.IsOpenAIOAuthLike() {
		return context.WithValue(ctx, pluginNativeToolsContextKey{}, c)
	}
	return ctx
}

func pluginNativeToolsContext(ctx context.Context) *gin.Context {
	c, _ := ctx.Value(pluginNativeToolsContextKey{}).(*gin.Context)
	return c
}

// The plugin removes this header from upstream replies and supplies it only
// after performing a Rust-only alias. Never expose the private bridge header.
func consumePluginToolAliases(c *gin.Context, response *http.Response) error {
	if response == nil {
		return nil
	}
	raw := response.Header.Get(pluginToolAliasesHeader)
	response.Header.Del(pluginToolAliasesHeader)
	response.Header.Del(pluginNativeToolsHeader)
	if c == nil || raw == "" {
		return nil
	}
	var reverse map[string]string
	if len(raw) > 256 || json.Unmarshal([]byte(raw), &reverse) != nil || len(reverse) != 1 {
		return &PluginTransportError{Code: "TOOL_ALIAS_RESPONSE", Message: "插件返回的工具名称映射无效", RequestSent: true}
	}
	original, ok := reverse[codexPythonToolAlias]
	if !ok || !strings.EqualFold(original, "python") {
		return &PluginTransportError{Code: "TOOL_ALIAS_RESPONSE", Message: "插件返回了不支持的工具名称映射", RequestSent: true}
	}
	mergeCodexToolNameReverse(c, reverse)
	return nil
}
