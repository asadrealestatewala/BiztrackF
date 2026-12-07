"use client";

import { Download, Smartphone } from "lucide-react";

// Configure via env (NEXT_PUBLIC_*) once the app is published / the APK is hosted.
const PLAY_URL =
  process.env.NEXT_PUBLIC_PLAY_STORE_URL ||
  "https://play.google.com/store/apps/details?id=uk.biztrack.app";
const APP_STORE_URL = process.env.NEXT_PUBLIC_APP_STORE_URL || "";
// The APK is hosted on our own server (fetched during deploy, see
// frontend/apk-download-url.txt and .github/workflows/deploy.yml).
const APK_URL = process.env.NEXT_PUBLIC_APK_URL || "/downloads/biztrack.apk";

function StoreLink({ href, label, children }: { href: string; label: string; children: React.ReactNode }) {
  const base = "inline-flex items-center gap-2 rounded-lg px-5 py-3 text-sm font-medium transition-colors";
  if (!href) {
    return (
      <span aria-disabled className={`${base} cursor-not-allowed bg-muted text-muted-foreground`}>
        {children} <span className="text-xs">(Coming soon)</span>
      </span>
    );
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" aria-label={label} className={`${base} bg-primary text-primary-foreground hover:opacity-90`}>
      {children}
    </a>
  );
}

/** Official Google Play badge (unaltered artwork, per Google's badge guidelines). */
function PlayBadge({ height = 64 }: { height?: number }) {
  return (
    <a href={PLAY_URL} target="_blank" rel="noopener noreferrer" aria-label="Get BizTrack on Google Play" className="inline-block">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/google-play-badge.png" alt="Get it on Google Play" style={{ height }} className="w-auto" />
    </a>
  );
}

function ApkLink() {
  return (
    <a href={APK_URL} className="inline-flex items-center gap-1.5 text-sm text-muted-foreground underline underline-offset-4 hover:text-foreground">
      <Download className="h-4 w-4" /> Or download the APK directly
    </a>
  );
}

export function MobileAppDownloadSection() {
  return (
    <section id="download" className="px-4 py-16 sm:px-6 lg:px-8">
      <div className="container mx-auto max-w-3xl text-center">
        <Smartphone className="mx-auto mb-4 h-10 w-10 text-primary" />
        <h2 className="mb-3 text-3xl font-bold">Get the BizTrack mobile app</h2>
        <p className="mb-8 text-muted-foreground">
          Run your business from anywhere on Android and iPhone.
        </p>
        <div className="flex flex-col items-center justify-center gap-4">
          <PlayBadge />
          <StoreLink href={APP_STORE_URL} label="Download BizTrack on the App Store">App Store</StoreLink>
          <ApkLink />
        </div>
      </div>
    </section>
  );
}

/** Compact card for logged-in tenant areas (profile / my space). */
export function MobileAppDownloadCard() {
  return (
    <div className="mt-6 rounded-xl border bg-card p-5">
      <div className="mb-3 flex items-center gap-2">
        <Smartphone className="h-5 w-5 text-primary" />
        <h3 className="font-semibold">BizTrack mobile app</h3>
      </div>
      <p className="mb-4 text-sm text-muted-foreground">
        Install BizTrack on your phone to work on the go.
      </p>
      <div className="flex flex-col items-start gap-3">
        <PlayBadge height={48} />
        <StoreLink href={APP_STORE_URL} label="Download BizTrack on the App Store">App Store</StoreLink>
        <ApkLink />
      </div>
    </div>
  );
}
