import WorkspaceNav from "../../components/workspace-nav";
import { Header } from "../../components/ui";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <><Header workspace /><div className="workspace-frame"><WorkspaceNav /><div className="workspace-main">{children}</div></div><footer>BLACKOUT SHIELD <span>LOCAL WORKSPACE</span></footer></>;
}
