import { useEffect, useState } from 'react';
import { AppShell } from '../components/layout/AppShell';
import TopologyPage from '../features/topology/TopologyPage';
import { DetectionPage, EventsPage, ExperimentsPage, FlowPage, OverviewPage, RiskPage, RoutingPage, TelemetryPage } from '../pages/OperationalPage';
import { DashboardProvider } from '../services/DashboardProvider';
import { pages, type PageId } from './navigation';

// The page lives in the URL hash (#/Telemetry) so views can be linked and reloaded.
const pageFromHash = (): PageId => {
  const id = decodeURIComponent(window.location.hash.replace(/^#\/?/, ''));
  return (pages as readonly string[]).includes(id) ? (id as PageId) : 'Network Topology';
};

export default function App() {
  const [page, setPageState] = useState<PageId>(pageFromHash);
  useEffect(() => {
    const onHash = () => setPageState(pageFromHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  const setPage = (next: PageId) => { window.location.hash = `/${encodeURIComponent(next)}`; };
  const view = {
    Overview: <OverviewPage />, 'Network Topology': <TopologyPage />, Telemetry: <TelemetryPage />,
    'Anomaly Detection': <DetectionPage />, 'Risk Intelligence': <RiskPage />, 'Adaptive Routing': <RoutingPage />,
    'Flow Management': <FlowPage />, 'Experiment Campaigns': <ExperimentsPage />, 'Event History': <EventsPage />,
  }[page];
  return <DashboardProvider><AppShell page={page} onNavigate={setPage}>{view}</AppShell></DashboardProvider>;
}
