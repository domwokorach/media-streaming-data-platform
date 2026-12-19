import { useState } from "react"
import { useApi } from "@/lib/api"

export interface Brands { enabled: boolean; attribution: string; broadcasters: { id: string; name: string; domain: string; logo: { url: string } | null }[]; channels: Record<string, string> }

export const useBrands = () => useApi<Brands>("/tv/brands")

const initials = (name: string) => name.split(/\s+/).map((w) => w[0]).join("").slice(0, 3).toUpperCase()

/** Broadcaster-level Brandfetch logo exactly as served by /tv/brands (the existing integration); initials whenever it is off or fails.
 *  Only https URLs from the API are used, and a failed image is replaced rather than left broken. */
export function BrandMark({ name, logo, size = 32 }: { name: string; logo?: { url: string } | null; size?: number }) {
  const [failed, setFailed] = useState(false)
  const url = logo?.url && /^https:\/\//.test(logo.url) ? logo.url : null
  const box = { width: size, height: size }
  if (!url || failed) {
    return <span aria-hidden="true" style={box} className="bg-muted text-muted-foreground inline-flex shrink-0 items-center justify-center rounded-md text-[10px] font-semibold">{initials(name)}</span>
  }
  return <img src={url} alt="" style={box} loading="lazy" decoding="async" referrerPolicy="strict-origin-when-cross-origin" className="shrink-0 rounded-md bg-white object-contain p-0.5" onError={() => setFailed(true)} />
}

/** Logo for a channel name via the server's channel to broadcaster mapping. */
export function ChannelMark({ name, brands, size = 20 }: { name: string; brands: Brands | null; size?: number }) {
  const id = brands?.channels[name]
  const b = id ? brands?.broadcasters.find((x) => x.id === id) : undefined
  return <BrandMark name={b?.name ?? name} logo={b?.logo} size={size} />
}
