import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { Shell } from "@/app/shell"
import { applyMode, readMode } from "@/app/theme"
import "./index.css"

applyMode(readMode())
createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode><TooltipProvider delay={300}><Shell /><Toaster position="bottom-right" /></TooltipProvider></StrictMode>,
)
