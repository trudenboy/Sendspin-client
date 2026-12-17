import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import McpConnectDialog from '@/components/settings/McpConnectDialog.vue'
import McpConnectSection from '@/components/settings/McpConnectSection.vue'
import TokensSection from '@/components/settings/TokensSection.vue'
import type { McpStatus } from '@/api/diagnostics'
import en from '@/i18n/locales/en.json'

const authApi = vi.hoisted(() => ({
  listTokens: vi.fn(),
  issueToken: vi.fn(),
  updateTokenMcpProfile: vi.fn(),
  revokeToken: vi.fn(),
}))
const diagnosticsApi = vi.hoisted(() => ({
  getMcpStatus: vi.fn(),
}))
const copyMock = vi.hoisted(() => vi.fn().mockResolvedValue(true))

vi.mock('@/api/auth', () => authApi)
vi.mock('@/api/diagnostics', () => diagnosticsApi)
vi.mock('@/utils/clipboard', () => ({ copyToClipboard: copyMock }))
vi.mock('@/composables/useIngress', () => ({ useIngress: () => ({ basePath: '', apiBase: '' }) }))

const STATUS: McpStatus = {
  enabled: true,
  endpoint: '/mcp',
  port: 63090,
  direct_url: 'http://192.168.10.10:63090/mcp',
  internal_url: 'http://85b1ecde-sendspin-bt-bridge-beta:63090/mcp',
  is_ha_addon: true,
  ingress_port_dynamic: true,
  auth_required: true,
  ha_discovery_profile: 'control',
  ha_discovery: {
    announced: true,
    uuid: 'disc-1',
    url: 'http://85b1ecde-sendspin-bt-bridge-beta:63090/mcp',
    reason: 'announced',
    last_error: null,
  },
  profiles: ['read_only', 'control', 'troubleshoot'],
  tool_counts: { read_only: 10, control: 16, troubleshoot: 17 },
  active_tokens_count: 1,
}

async function openWizard() {
  setActivePinia(createPinia())
  const w = mount(McpConnectDialog, {
    props: { modelValue: false, status: STATUS },
    global: {
      plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })],
      stubs: { Teleport: true },
    },
  })
  await w.setProps({ modelValue: true })
  await flushPromises()
  return w
}

describe('McpConnectDialog and TokensSection', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('switches standard MCP formats, issues a token, copies snippet, and tests connection', async () => {
    authApi.issueToken.mockResolvedValue({
      token: 'plain-secret-mcp-tok',
      record: { id: 'tok-1', label: 'mcp-client', mcp_profile: 'troubleshoot' },
    })
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ jsonrpc: '2.0', id: 1, result: { tools: new Array(17).fill({ name: 'x' }) } }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    const w = await openWizard()

    // No vendor/implementation names in dialog copy
    for (const vendor of ['Claude', 'Cursor', 'VS Code', 'Deepseek', 'OpenAI']) {
      expect(w.text()).not.toContain(vendor)
    }

    // Default 'prompt' format includes direct_url and Streamable HTTP / MCP protocol details
    const snippetEl = () => w.get('[data-testid="mcp-connect-snippet"]').text()
    expect(snippetEl()).toContain('http://192.168.10.10:63090/mcp')
    expect(snippetEl()).toContain('Streamable HTTP')
    expect(snippetEl()).toContain('MCP 2025-03-26')
    expect(snippetEl()).toContain('<YOUR_MCP_TOKEN>')

    // Choose Troubleshoot profile
    const profileBtn = w.findAll('button').find((b) => b.text().includes('Troubleshoot (17 tools)'))!
    await profileBtn.trigger('click')

    // Generate token in 1 click -> injects plaintext token into all standard formats
    const createBtn = w.findAll('button').find((b) => b.text().includes('Create token & fill config'))!
    await createBtn.trigger('click')
    await flushPromises()

    expect(authApi.issueToken).toHaveBeenCalledWith('mcp-client', 'troubleshoot')
    expect(snippetEl()).toContain('plain-secret-mcp-tok')
    expect(snippetEl()).not.toContain('<YOUR_MCP_TOKEN>')

    // Switch through JSON (mcpServers) and Streamable HTTP formats
    const tab = (label: string) => w.findAll('button[role="tab"]').find((b) => b.text().includes(label))!

    await tab('JSON (mcpServers)').trigger('click')
    const jsonParsed = JSON.parse(snippetEl())
    expect(jsonParsed.mcpServers['sendspin-bt-bridge'].type).toBe('http')
    expect(jsonParsed.mcpServers['sendspin-bt-bridge'].url).toBe('http://192.168.10.10:63090/mcp')
    expect(jsonParsed.mcpServers['sendspin-bt-bridge'].headers.Authorization).toBe('Bearer plain-secret-mcp-tok')

    await tab('Streamable HTTP').trigger('click')
    expect(snippetEl()).toContain('Transport: Streamable HTTP')
    expect(snippetEl()).toContain('Protocol: MCP 2025-03-26')
    expect(snippetEl()).toContain('Endpoint URL: http://192.168.10.10:63090/mcp')
    expect(snippetEl()).toContain('Internal URL: http://85b1ecde-sendspin-bt-bridge-beta:63090/mcp')
    expect(snippetEl()).toContain('Header: Authorization: Bearer plain-secret-mcp-tok')

    // Copy snippet
    const copyBtn = w.findAll('button').find((b) => b.text() === 'Copy')!
    await copyBtn.trigger('click')
    await flushPromises()
    expect(copyMock).toHaveBeenCalledOnce()

    // Live test connection calls /mcp with the issued bearer token
    const testBtn = w.findAll('button').find((b) => b.text().includes('Test connection'))!
    await testBtn.trigger('click')
    await flushPromises()

    expect(fetchMock).toHaveBeenCalledWith(
      '/mcp',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({
          Authorization: 'Bearer plain-secret-mcp-tok',
        }),
      }),
    )
    expect(w.text()).toContain('Connected cleanly — 17 tools available.')

    // Closing dialog clears sensitive token from memory
    await w.setProps({ modelValue: false })
    await w.setProps({ modelValue: true })
    await flushPromises()
    expect(snippetEl()).toContain('<YOUR_MCP_TOKEN>')
    expect(snippetEl()).not.toContain('plain-secret-mcp-tok')
  })

  it('manages active MCP token profiles inside McpConnectSection and keeps TokensSection free of MCP selects', async () => {
    setActivePinia(createPinia())
    diagnosticsApi.getMcpStatus.mockResolvedValue(STATUS)
    authApi.listTokens.mockResolvedValue({
      tokens: [
        { id: 't-1', label: 'cursor-agent', created: null, last_used: null, mcp_profile: 'read_only' },
        { id: 't-2', label: 'plain-api', created: null, last_used: null, mcp_profile: 'disabled' },
      ],
    })
    authApi.updateTokenMcpProfile.mockResolvedValue({
      id: 't-1',
      label: 'cursor-agent',
      created: null,
      last_used: null,
      mcp_profile: 'control',
    })

    const mcpSection = mount(McpConnectSection, {
      global: { plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })] },
    })
    await flushPromises()

    const listEl = mcpSection.get('[data-testid="mcp-active-tokens"]')
    expect(listEl.text()).toContain('cursor-agent')
    expect(listEl.text()).not.toContain('plain-api')

    const rowSelect = listEl.get('select')
    expect((rowSelect.element as HTMLSelectElement).value).toBe('read_only')

    await rowSelect.setValue('control')
    await flushPromises()

    expect(authApi.updateTokenMcpProfile).toHaveBeenCalledWith('t-1', 'control')

    const tokensSection = mount(TokensSection, {
      global: { plugins: [createI18n({ legacy: false, locale: 'en', messages: { en } })] },
    })
    await flushPromises()
    expect(tokensSection.findAll('select')).toHaveLength(0)
    expect(tokensSection.text()).toContain('MCP')
  })
})
