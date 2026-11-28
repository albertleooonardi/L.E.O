"""Suggested connectors: well-known remote MCP servers that Settings offers to add in one click.

`auth: "none"` entries answer tools/list without a sign-in; each was checked live (an MCPClient session and
list_tools) before being marked `verified`. `auth: "oauth"` entries advertise OAuth with automatic client
registration, but nobody has signed in to them from L.E.O. yet, so they stay unverified ("not tested yet").
Services that need a pasted client ID (GitHub, Asana) are left out.
"""


def _entry(id, name, url, auth, description, verified=False):
    return {"id": id, "name": name, "url": url, "auth": auth, "description": description, "verified": verified}


CATALOG = [
    _entry("context7", "Context7", "https://mcp.context7.com/mcp", "none", "Up-to-date docs and code examples for libraries", True),
    _entry("deepwiki", "DeepWiki", "https://mcp.deepwiki.com/mcp", "none", "Ask questions about public GitHub repositories", True),
    _entry("microsoft-learn", "Microsoft Learn", "https://learn.microsoft.com/api/mcp", "none", "Search Microsoft and Azure documentation", True),
    _entry("cloudflare-docs", "Cloudflare Docs", "https://docs.mcp.cloudflare.com/mcp", "none", "Search Cloudflare documentation", True),
    _entry("hugging-face", "Hugging Face", "https://huggingface.co/mcp", "none", "Find models, datasets and Spaces on the Hub", True),
    _entry("notion", "Notion", "https://mcp.notion.com/mcp", "oauth", "Search and edit your Notion pages and databases"),
    _entry("linear", "Linear", "https://mcp.linear.app/mcp", "oauth", "Find, create and update Linear issues"),
    _entry("sentry", "Sentry", "https://mcp.sentry.dev/mcp", "oauth", "Look into Sentry errors and issues"),
    _entry("atlassian", "Atlassian", "https://mcp.atlassian.com/v1/mcp", "oauth", "Jira issues and Confluence pages"),
    _entry("vercel", "Vercel", "https://mcp.vercel.com", "oauth", "Vercel projects, deployments and logs"),
    _entry("supabase", "Supabase", "https://mcp.supabase.com/mcp", "oauth", "Manage Supabase projects and databases"),
    _entry("stripe", "Stripe", "https://mcp.stripe.com", "oauth", "Stripe customers, payments and docs"),
    _entry("canva", "Canva", "https://mcp.canva.com/mcp", "oauth", "Find and create Canva designs"),
    _entry("figma", "Figma", "https://mcp.figma.com/mcp", "oauth", "Read Figma designs for code"),
]
