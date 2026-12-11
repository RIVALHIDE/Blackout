import { Section } from "../../../components/ui";
import { WorkspaceSettings } from "../../../components/workspace-settings";
import { ThemeSelector } from "../../../components/workspace-theme";

export default function Settings() {
  return <main className="content">
    <p className="micro">SYSTEM / PREFERENCES</p>
    <h1>Workspace settings</h1>
    <WorkspaceSettings />
    <Section title="Appearance"><ThemeSelector /></Section>
  </main>;
}
