import type { ReactNode } from 'react'

export type WorkspaceSection =
  | 'overview'
  | 'explorer'
  | 'change'
  | 'land-cover'
  | 'trends'
  | 'evidence'
  | 'reports'

interface SidebarNavigationProps {
  activeSection: WorkspaceSection
  onNavigate: (section: WorkspaceSection) => void
}

const navigation: Array<{
  id: WorkspaceSection
  label: string
  group: 'Workspace' | 'Analysis'
}> = [
  { id: 'overview', label: 'Overview', group: 'Workspace' },
  { id: 'explorer', label: 'Satellite explorer', group: 'Workspace' },
  { id: 'change', label: 'Change analysis', group: 'Analysis' },
  { id: 'land-cover', label: 'Land-cover comparison', group: 'Analysis' },
  { id: 'trends', label: 'Historical trends', group: 'Analysis' },
  { id: 'evidence', label: 'Evidence centre', group: 'Analysis' },
  { id: 'reports', label: 'Environmental reports', group: 'Analysis' },
]

const glyphs: Record<WorkspaceSection, ReactNode> = {
  overview: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" />
    </>
  ),
  explorer: (
    <>
      <path d="M3 6.5 9 3l6 3.5L21 3v14.5L15 21l-6-3.5L3 21V6.5Z" />
      <path d="M9 3v14.5M15 6.5V21" />
    </>
  ),
  change: (
    <>
      <path d="M4 17.5 9.5 12l3.5 3.5L20 8" />
      <path d="M15.5 8H20v4.5" />
    </>
  ),
  'land-cover': (
    <>
      <path d="M12 21c4.5-2.2 7-5.8 7-10.2V4l-7-2-7 2v6.8C5 15.2 7.5 18.8 12 21Z" />
      <path d="M8.5 13.5c2.5 0 4.5-2 4.5-4.5-2.5 0-4.5 2-4.5 4.5Zm4.5 0c0-2.5 2-4.5 4.5-4.5 0 2.5-2 4.5-4.5 4.5Z" />
    </>
  ),
  trends: (
    <>
      <path d="M3 18h18M5 15l4-4 3 2 6-7" />
      <path d="M15 6h3v3" />
    </>
  ),
  evidence: (
    <>
      <path d="M5 3h10l4 4v14H5V3Z" />
      <path d="M14 3v5h5M8 12h8M8 16h8" />
    </>
  ),
  reports: (
    <>
      <path d="M5 3h14v18H5z" />
      <path d="M8 7h8M8 11h8M8 15h5" />
    </>
  ),
}

export function SidebarNavigation({
  activeSection,
  onNavigate,
}: SidebarNavigationProps) {
  const groups = ['Workspace', 'Analysis'] as const

  return (
    <aside className="sidebar">
      <a className="brand" href="/" aria-label="TerraWatch AI home">
        <span className="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 32 32" fill="none">
            <path
              d="M25.5 6.5C16 6.4 8.3 9.3 7 16.2c-.8 4.1 2.2 7.3 6.3 6.4 6.9-1.5 9.5-9 12.2-16.1Z"
              fill="currentColor"
            />
            <path
              d="M6 26c4.3-6.1 9.2-10.1 15.4-13.6"
              stroke="white"
              strokeWidth="1.7"
              strokeLinecap="round"
            />
          </svg>
        </span>
        <span>
          TerraWatch <strong>AI</strong>
        </span>
      </a>

      <div className="sidebar-workspace">
        <span className="workspace-avatar" aria-hidden="true">T</span>
        <span>
          <strong>Monitoring workspace</strong>
          <small>Satellite intelligence</small>
        </span>
        <span className="workspace-chevron" aria-hidden="true">⌄</span>
      </div>

      <nav className="sidebar-nav" aria-label="Main navigation">
        {groups.map((group) => (
          <div className="nav-group" key={group}>
            <p className="nav-group-label">{group}</p>
            {navigation
              .filter((item) => item.group === group)
              .map((item) => (
                <button
                  aria-current={activeSection === item.id ? 'page' : undefined}
                  className={`nav-item${activeSection === item.id ? ' nav-item--active' : ''}`}
                  key={item.id}
                  onClick={() => onNavigate(item.id)}
                  type="button"
                >
                  <svg
                    aria-hidden="true"
                    className="nav-icon"
                    fill="none"
                    stroke="currentColor"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="1.6"
                    viewBox="0 0 24 24"
                  >
                    {glyphs[item.id]}
                  </svg>
                  <span>{item.label}</span>
                </button>
              ))}
          </div>
        ))}
      </nav>

      <div className="sidebar-note">
        <span className="note-mark" aria-hidden="true">i</span>
        <p>Observations indicate change. They do not prove its cause.</p>
      </div>

      <div className="sidebar-footer">
        <span className="footer-orbit" aria-hidden="true">
          <span />
        </span>
        <span>
          <strong>TerraWatch AI</strong>
          <small>Evidence-led monitoring</small>
        </span>
      </div>
    </aside>
  )
}
