import DatasetWorkspace from "../../../../../components/dataset-workspace";

export default async function InitialReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <DatasetWorkspace id={id} view="report" />;
}
