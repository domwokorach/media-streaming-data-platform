import { cn } from "@/lib/utils"

/** Google Material Symbols (the same icon font the navigation has always used). Decorative unless a label is given. Size via className (default 20px). */
export function MIcon({ name, className, label }: { name: string; className?: string; label?: string }) {
  return <span className={cn("material-symbols-outlined text-[20px] leading-none select-none", className)} aria-hidden={label ? undefined : true} aria-label={label} role={label ? "img" : undefined}>{name}</span>
}
