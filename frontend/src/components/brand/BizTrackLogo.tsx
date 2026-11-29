"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { cn } from "@/src/lib/utils";
import { useTenantLogo } from "@/src/hooks/useTenantLogo";

const LOGO_ASPECT = 671 / 503;

const HEIGHTS = {
  sm: 28,
  md: 36,
  lg: 48,
  hero: 96,
} as const;

type BizTrackLogoSize = keyof typeof HEIGHTS;

interface BizTrackLogoProps {
  size?: BizTrackLogoSize;
  variant?: "full" | "icon";
  showText?: boolean;
  className?: string;
  href?: string;
  /** Show the workspace's own logo when the tenant has set one. */
  useWorkspaceLogo?: boolean;
}

export function BizTrackLogo({
  size = "md",
  variant = "full",
  showText = false,
  className,
  href,
  useWorkspaceLogo = false,
}: BizTrackLogoProps) {
  const tenantLogo = useTenantLogo(useWorkspaceLogo);
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  useEffect(() => setFailedSrc(null), [tenantLogo]);
  const custom =
    useWorkspaceLogo && variant === "full" && tenantLogo !== failedSrc
      ? tenantLogo
      : null;
  const height = HEIGHTS[size];
  const src = variant === "icon" ? "/biztrack-icon.png" : "/biztrack-logo.png";
  const width = variant === "icon" ? height : Math.round(height * LOGO_ASPECT);

  const image = custom ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={custom}
      alt="Workspace logo"
      style={{ height, maxWidth: width * 1.6 }}
      className="object-contain"
      onError={() => setFailedSrc(custom)}
    />
  ) : (
    <Image
      src={src}
      alt="BizTrack"
      height={height}
      width={width}
      className="object-contain"
      priority={size === "hero"}
    />
  );

  const content = (
    <div className={cn("flex items-center gap-2.5", className)}>
      {image}
      {showText ? (
        <span className="text-xl font-bold tracking-tight">BizTrack</span>
      ) : null}
    </div>
  );

  if (href) {
    return (
      <Link href={href} className="inline-flex shrink-0">
        {content}
      </Link>
    );
  }

  return content;
}
