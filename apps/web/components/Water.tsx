"use client";

import { useEffect, useRef } from "react";
import { startWater } from "@/lib/water";

export function Water() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  useEffect(() => (canvasRef.current ? startWater(canvasRef.current) : undefined), []);
  return <canvas ref={canvasRef} className="water" aria-hidden="true" />;
}
