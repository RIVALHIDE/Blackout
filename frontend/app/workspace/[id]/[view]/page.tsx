import PrivateCounts from "../../../../components/private-counts";
import { notFound } from "next/navigation";
import DatasetWorkspace from "../../../../components/dataset-workspace";

import ProtectionWorkspace from "../../../../components/protection-workspace";

export default async function DatasetPage({ params }: { params: Promise<{ id: string; view: string }> }) {
  const { id, view } = await params;
  if (view === "aggregates") return <PrivateCounts key={id} id={id} />;
  if (view === "protect" || view === "execution" || view === "optimize" || view === "audit" || view === "release") {
    return <ProtectionWorkspace id={id} view={view} />;
  }
  if (view !== "inspect" && view !== "risk") notFound();
  return <DatasetWorkspace id={id} view={view} />;
}
