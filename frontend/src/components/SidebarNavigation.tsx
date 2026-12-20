import type { ReactNode } from 'react'

export type WorkspaceSection =
  | 'overview'
  | 'analysis-report'
  | 'new-analysis'
  | 'monitoring-map'
  | 'history'
  | 'methodology'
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
}> = [
  { id: 'overview', label: 'Overview' },
  { id: 'analysis-report', label: 'Analysis report' },
  { id: 'new-analysis', label: 'New analysis' },
  { id: 'monitoring-map', label: 'Monitoring map' },
  { id: 'history', label: 'Analysis history' },
  { id: 'reports', label: 'Reports' },
  { id: 'methodology', label: 'Methodology' },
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
  'analysis-report': (
    <>
      <path d="M5 3h14v18H5z" />
      <path d="M8 7h8M8 11h8M8 15h5" />
    </>
  ),
  'new-analysis': (
    <>
      <path d="M3 6.5 9 3l6 3.5L21 3v14.5L15 21l-6-3.5L3 21V6.5Z" />
      <path d="M9 3v14.5M15 6.5V21" />
    </>
  ),
  'monitoring-map': (
    <>
      <path d="M3 6.5 9 3l6 3.5L21 3v14.5L15 21l-6-3.5L3 21V6.5Z" />
      <path d="M9 3v14.5M15 6.5V21" />
    </>
  ),
  history: (
    <>
      <path d="M3 12a9 9 0 1 0 2.64-6.36L3 8" />
      <path d="M3 3v5h5M12 7v5l3 2" />
    </>
  ),
  methodology: (
    <>
      <path d="M5 3h10l4 4v14H5V3Z" />
      <path d="M14 3v5h5M8 12h8M8 16h6" />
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
  return (
    <aside className="sidebar">
      <a className="brand" href="/" aria-label="TerraScope AI home">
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
        <span className="brand-copy">
          TERRASCOPE <strong>AI</strong>
          <small>Environmental intelligence</small>
        </span>
      </a>

      <div className="sidebar-workspace">
        <span className="workspace-avatar" aria-hidden="true">T</span>
        <span>
          <strong>Monitoring workspace</strong>
          <small>Satellite-powered intelligence</small>
        </span>
        <span className="workspace-chevron" aria-hidden="true">⌄</span>
      </div>

      <nav className="sidebar-nav" aria-label="Main navigation">
        <p className="nav-group-label">Workspace</p>
        {navigation.map((item) => (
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
      </nav>

      <div className="sidebar-note">
        <span className="note-mark" aria-hidden="true">i</span>
        <p>Satellite observations reveal change. They do not establish its cause.</p>
      </div>

      <div className="sidebar-footer">
        <span className="footer-orbit" aria-hidden="true">
          <span />
        </span>
        <span>
          <strong>Satellite-powered</strong>
          <small>Environmental intelligence</small>
        </span>
      </div>
    </aside>
  )
}
