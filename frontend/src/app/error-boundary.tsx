import { Component, type ReactNode } from "react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"

export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) { return { error } }
  componentDidUpdate(prev: { resetKey?: string }) { if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null }) }
  render() {
    if (!this.state.error) return this.props.children
    return (
      <Alert variant="destructive" role="alert" className="m-4 max-w-2xl">
        <AlertTitle>This page failed to render</AlertTitle>
        <AlertDescription>
          <p className="break-words">{this.state.error.message}</p>
          <Button size="sm" variant="outline" className="mt-3" onClick={() => this.setState({ error: null })}>Try again</Button>
        </AlertDescription>
      </Alert>
    )
  }
}
