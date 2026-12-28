import { Scale } from "lucide-react";
import { cn } from "@/lib/utils";

export function CitedMark({
  className,
  iconSize = 18,
}: {
  className?: string;
  iconSize?: number;
}) {
  return (
    <div
      className={cn(
        "flex h-8 w-8 items-center justify-center rounded-lg bg-accent/10 text-accent",
        className,
      )}
    >
      <Scale size={iconSize} />
    </div>
  );
}
