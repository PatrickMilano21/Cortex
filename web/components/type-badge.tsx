import { Badge } from "@/components/ui/badge";
import { Link2, MessageCircle, Video, FileText } from "lucide-react";

const icons: Record<string, React.ComponentType<{ className?: string }>> = {
  link: Link2,
  tweet: MessageCircle,
  video: Video,
  text: FileText,
};

export function TypeBadge({ type }: { type: string }) {
  const Icon = icons[type] || FileText;
  return (
    <Badge variant="secondary" className="gap-1">
      <Icon className="h-3 w-3" />
      {type}
    </Badge>
  );
}
