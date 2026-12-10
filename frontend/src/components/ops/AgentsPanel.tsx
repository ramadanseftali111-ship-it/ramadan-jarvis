import { useQuery } from "@tanstack/react-query";
import { HardDrive, KeyRound, ShieldOff } from "lucide-react";
import { apiGet } from "@/lib/api";
import { AGENT_STATUS_LABEL, formatDateTime, opsKeys } from "@/lib/ops";
import type { AgentStatus, AgentView } from "@/lib/ops";
import { OpsEmpty, OpsError, OpsHead, Tag } from "@/components/ops/shared";
import type { Tone } from "@/components/ops/shared";

const STATUS_TONE: Record<AgentStatus, Tone> = { online: "green", offline: "amber", never_seen: "slate" };

export default function AgentsPanel() {
  const agents = useQuery({ queryKey: opsKeys.agents, queryFn: () => apiGet<AgentView[]>("/agents"), refetchInterval: 15000 });
  const list = agents.isError ? [] : agents.data ?? [];
  const online = list.filter((agent) => agent.status === "online").length;

  return (
    <div className="report-page" data-testid="agents-page">
      <OpsHead eyebrow="OPERASYON / WINDOWS AJANLARI · CANLI VERİ" title="Ajan kayıt defteri" description="Windows ajanları kayıt anahtarıyla kendini kaydeder ve düzenli kalp atışı gönderir. Bu fazda hiçbir ajana komut gönderilmez; bilgisayar kontrolü kapalıdır." aside={<Tag tone={online ? "green" : "slate"} testId="agents-online-tag"><HardDrive size={12} /> {online} / {list.length} ÇEVRİMİÇİ</Tag>} />

      <div className="hud-card ops-guide" data-testid="agent-registration-guide">
        <div className="card-label"><div className="eyebrow flex items-center gap-2"><KeyRound size={13} /> AJAN KAYIT PROTOKOLÜ</div><Tag tone="rose"><ShieldOff size={12} /> KONTROL KAPALI</Tag></div>
        <ol className="ops-steps">
          <li><span className="mono">POST /api/agents/register</span> — başlık <span className="mono">X-Enrollment-Key</span> (sunucu .env içindeki AGENT_ENROLLMENT_KEY). Yanıtta bir kerelik <span className="mono">agent_token</span> döner; sunucu yalnızca özetini saklar.</li>
          <li><span className="mono">POST /api/agents/{"{id}"}/heartbeat</span> — başlık <span className="mono">X-Agent-Token</span>. 90 saniye kalp atışı gelmezse ajan ÇEVRİMDIŞI görünür.</li>
          <li>Kayıt anahtarı bu panelde gösterilmez; Windows ajan yazılımı bir sonraki fazda onayınızla hazırlanacak.</li>
        </ol>
      </div>

      <OpsError show={agents.isError} testId="agents-error" />
      <div className="ops-list" data-testid="agent-list">
        {agents.isLoading ? <div className="ops-skeleton" /> : list.length === 0 ? <OpsEmpty text="Henüz kayıtlı Windows ajanı yok." testId="agent-empty-state" /> : list.map((agent) => (
          <div className="ops-row" key={agent.id} data-testid={`agent-row-${agent.id}`}>
            <div className="status-icon"><HardDrive size={16} /></div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="ops-row-title" data-testid="agent-row-name">{agent.name}</span>
                <Tag tone={STATUS_TONE[agent.status]} testId="agent-row-status">{AGENT_STATUS_LABEL[agent.status]}</Tag>
                <Tag tone="rose" testId="agent-row-control">KONTROL {agent.control_enabled ? "AÇIK" : "KAPALI"}</Tag>
              </div>
              <p className="ops-row-text mono">{agent.hostname} · {agent.os_version || "OS bilinmiyor"} · ajan v{agent.agent_version}</p>
              <div className="ops-row-meta mono" data-testid="agent-row-heartbeat">
                KAYIT {formatDateTime(agent.registered_at)} · SON KALP ATIŞI {formatDateTime(agent.last_heartbeat_at)}
                {agent.seconds_since_heartbeat !== null && ` (${agent.seconds_since_heartbeat} sn önce)`} · {agent.heartbeat_count} ATIŞ
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
