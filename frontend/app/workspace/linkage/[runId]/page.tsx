import LinkageResult from "../../../../components/linkage-result";

export default async function SavedLinkagePage({ params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  return <LinkageResult key={runId} id={runId} />;
}
