import { useState } from 'react';
import { AppShell } from '../components/layout/AppShell';
import TopologyPage from '../features/topology/TopologyPage';
import { DetectionPage, EventsPage, ExperimentsPage, FlowPage, OverviewPage, RiskPage, RoutingPage, TelemetryPage } from '../pages/OperationalPage';
import type { PageId } from './navigation';

export default function App() {
  const [page, setPage] = useState<PageId>('Network Topology');
  const view = {
    Overview: <OverviewPage />, 'Network Topology': <TopologyPage />, Telemetry: <TelemetryPage />,
    'Anomaly Detection': <DetectionPage />, 'Risk Intelligence': <RiskPage />, 'Adaptive Routing': <RoutingPage />,
    'Flow Management': <FlowPage />, 'Experiment Campaigns': <ExperimentsPage />, 'Event History': <EventsPage />,
  }[page];
  return <AppShell page={page} onNavigate={setPage}>{view}</AppShell>;
}
