# Connect the B&R MCP server to Codex

These steps use **AS Code 6.9** and local Codex on Windows. The B&R server gives Codex access to Automation Help, B&R Community posts and curated project examples. [B&R AI assistance](https://help.br-automation.com/en/6/ascode/introduction/ai_assistance/ai_assistance.html)

## 1. Copy the configuration from AS Code

In VS Code with AS Code 6.9 installed, press **Ctrl+Shift+P**, select **AS Code: Copy B&R MCP Server Config**, and choose **Generic JSON**. Inspect the copied JSON locally. Capture the server URL and the JWT from the `Authorization` value after `Bearer`. Keep the token out of chats and Git. [B&R setup instructions](https://help.br-automation.com/en/6/ascode/introduction/ai_assistance/bnr_mcp_server.html)

## 2. Add the server to Codex

In Windows, open **Edit environment variables for your account** and create a user variable named `BNR_AS_CODE_MCP_TOKEN`. Paste the JWT as its value. Append this entry to `%USERPROFILE%\.codex\config.toml`, or update the existing `bnr_as_code` entry. Use the URL from AS Code if it differs from the published URL below. [B&R endpoint](https://community.br-automation.com/t/release-2026-use-as-code-ai-companion-mcp-server-with-any-ai-assistant-using-jwt-from-as-code-6-9-github-copilot-continue-dev-more/11705) · [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

```toml
[mcp_servers.bnr_as_code]
url = "https://app-prod-bnr-as-copilot-api.azurewebsites.net/mcp/"
bearer_token_env_var = "BNR_AS_CODE_MCP_TOKEN"
```

## 3. Verify the connection

Quit and reopen Codex so it picks up the environment variable. In a new local chat, type `/mcp` and check that `bnr_as_code` is connected. Try this prompt:

> Use the B&R MCP server to find the mapp 6D 3.9 simulation requirements and return the B&R Help link.

If the server returns HTTP 401, copy a fresh token from AS Code, update the Windows user variable and reopen Codex. [Codex connection checks](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)
