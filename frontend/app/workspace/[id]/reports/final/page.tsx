import ProtectionWorkspace from "../../../../../components/protection-workspace";

export default async function FinalReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ProtectionWorkspace id={id} view="final" />;
}
