import { Loader2 } from "lucide-react";
import { AdminOnly } from "@/components/admin/research/AdminOnly";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import {
  CLUB_REQUEST_STATUSES,
  telegramUrl,
  useClubRequests,
  useSetClubRequestStatus,
  whatsappUrl,
  type ClubRequestRow,
  type ClubRequestStatus,
} from "@/hooks/useClubRequests";

const STATUS_LABEL: Record<ClubRequestStatus, string> = {
  new: "Новая",
  contacted: "Связались",
  done: "Отчёт сделан",
  declined: "Отказ",
};

const dateTime = (iso: string) =>
  new Date(iso).toLocaleString("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function RequestCard({ row }: { row: ClubRequestRow }) {
  const setStatus = useSetClubRequestStatus();
  const { toast } = useToast();
  const chat = row.channel === "whatsapp" ? whatsappUrl(row.phone) : telegramUrl(row.phone);

  return (
    <Card className={row.status === "new" ? "border-primary/60" : undefined}>
      <CardContent className="space-y-3 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <p className="text-lg font-semibold">{row.club}</p>
            <p className="text-sm text-muted-foreground">{row.contact_name} · {dateTime(row.created_at)}{row.language ? ` · ${row.language.toUpperCase()}` : ""}</p>
          </div>
          <div className="flex items-center gap-2">
            {row.status === "new" && <Badge>Новая</Badge>}
            <Select
              value={row.status}
              onValueChange={(status) => setStatus.mutate({ id: row.id, status: status as ClubRequestStatus }, {
                onError: () => toast({ title: "Не удалось сменить статус", variant: "destructive" }),
              })}
            >
              <SelectTrigger className="w-40"><SelectValue /></SelectTrigger>
              <SelectContent>
                {CLUB_REQUEST_STATUSES.map((s) => <SelectItem key={s} value={s}>{STATUS_LABEL[s]}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <a className="font-medium text-primary underline underline-offset-4" href={chat} target="_blank" rel="noreferrer">
            Написать в {row.channel === "whatsapp" ? "WhatsApp" : "Telegram"}
          </a>
          <span className="font-mono">{row.phone}</span>
          {row.video_url && (
            <a className="text-primary underline underline-offset-4" href={row.video_url} target="_blank" rel="noreferrer">Видео матча</a>
          )}
        </div>
        {row.comment && <p className="whitespace-pre-wrap text-sm text-muted-foreground">{row.comment}</p>}
      </CardContent>
    </Card>
  );
}

function ClubRequestsPanel() {
  const requests = useClubRequests();
  const rows = requests.data ?? [];
  const fresh = rows.filter((r) => r.status === "new").length;

  return (
    <div className="container mx-auto max-w-4xl space-y-6 px-4 py-10">
      <header className="space-y-1">
        <h1 className="text-3xl font-bold">Заявки клубов на анализ матча</h1>
        <p className="text-muted-foreground">
          С публичной страницы opensport.app/clubs. {fresh > 0 ? `Новых: ${fresh}.` : "Новых нет."}
        </p>
      </header>
      {requests.isLoading && <div className="flex justify-center py-20"><Loader2 className="h-8 w-8 animate-spin text-primary" /></div>}
      {requests.isError && <p className="text-destructive">Не удалось загрузить заявки.</p>}
      {requests.isSuccess && rows.length === 0 && <p className="text-muted-foreground">Заявок пока нет.</p>}
      <div className="space-y-3">
        {rows.map((row) => <RequestCard key={row.id} row={row} />)}
      </div>
    </div>
  );
}

/** Internal list of /clubs requests. Only for rows in public.admin_users. */
export default function AdminClubRequests() {
  return <AdminOnly><ClubRequestsPanel /></AdminOnly>;
}
