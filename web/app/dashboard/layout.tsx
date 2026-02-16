import { NavSidebar } from "@/components/nav-sidebar";
import { CommandMenu } from "@/components/command-menu";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <NavSidebar />
      <main className="flex-1 md:ml-56">
        <div className="container mx-auto max-w-6xl p-6 pt-16 md:pt-6">
          {children}
        </div>
      </main>
      <CommandMenu />
    </div>
  );
}
