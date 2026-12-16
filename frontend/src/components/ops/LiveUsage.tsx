import { useQuery } from "@tanstack/react-query";
import { Cpu, MemoryStick } from "lucide-react";
import { apiGet } from "@/lib/api";

interface MachineUsage {
  cpu_percent: number;
  ram_percent: number;
  ram_used: number;
  ram_total: number;
  read_at: string;
}

/**
 * Live CPU/RAM chip backed by the lightweight GET /machine/usage endpoint.
 * Polls every 4 s, stops in background tabs, and degrades to a safe message
 * instead of crashing when the API is unreachable.
 */
export default function LiveUsage() {
  const usage = useQuery({
    queryKey: ["ops", "machine", "usage"],
    queryFn: () => apiGet<MachineUsage>("/machine/usage"),
    refetchInterval: 4000,
    refetchIntervalInBackground: false,
    staleTime: 3000,
    retry: false,
  });
  const data = usage.data;
  const unavailable = usage.isError || (!data && !usage.isLoading && !usage.isPending);
  const percent = (value?: number) => (typeof value === "number" ? `${Math.round(value)}%` : "…");
  return (
    <div className="flex items-center gap-3" data-testid="live-usage" title="Canlı CPU / RAM kullanımı">
      {unavailable ? (
        <span className="text-[11px] text-rose-300" data-testid="live-usage-error">CPU/RAM verisi alınamıyor</span>
      ) : (
        <>
          <span className="flex items-center gap-1 text-[11px] text-cyan-200" data-testid="live-usage-cpu">
            <Cpu size={12} /> {percent(data?.cpu_percent)}
          </span>
          <span className="flex items-center gap-1 text-[11px] text-cyan-200" data-testid="live-usage-ram">
            <MemoryStick size={12} /> {percent(data?.ram_percent)}
          </span>
        </>
      )}
    </div>
  );
}
