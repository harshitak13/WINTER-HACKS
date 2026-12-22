// STAND-IN written by Person D: without a list of weddings nobody can reach the other pages.
// Person A owns this file (branch venue/editor-ui) and replaces it.
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { useCreateEvent, useEvents, useVenueTemplates } from "@/api/venue";
import { Button, Dialog, EmptyState, Input, Select, Skeleton } from "@/components/ui";
import { useLang } from "@/i18n";

const today = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in local time

export default function Events() {
  const events = useEvents();
  const templates = useVenueTemplates();
  const create = useCreateEvent();
  const navigate = useNavigate();
  const { t, locale } = useLang();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [date, setDate] = useState(today);
  const [templateId, setTemplateId] = useState("");

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const template = templateId || templates.data?.[0]?.id;
    if (!name.trim() || !template) return;
    create.mutate(
      { name: name.trim(), date, templateId: template },
      {
        onSuccess: (event) => {
          toast.success(t("events.created"));
          navigate(`/events/${event.id}/guests`);
        },
        onError: (err) => toast.error(err.message),
      },
    );
  };

  return (
    <div className="mx-auto max-w-4xl space-y-4 p-4">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-maroon">{t("events.title")}</h1>
        <Button onClick={() => setOpen(true)}>{t("events.new")}</Button>
      </div>

      {events.isPending && <Skeleton className="h-28" />}
      {events.isError && (
        <div className="rounded-2xl bg-white p-6 text-center shadow-sm">
          <p className="mb-3 text-red-700">{t("events.loadFailed", { msg: events.error.message })}</p>
          <Button variant="secondary" onClick={() => void events.refetch()}>{t("common.tryAgain")}</Button>
        </div>
      )}
      {events.data?.length === 0 && (
        <div className="rounded-2xl bg-white shadow-sm">
          <EmptyState icon="💍" title={t("events.emptyTitle")} action={<Button onClick={() => setOpen(true)}>{t("events.createFirst")}</Button>}>
            {t("events.emptyBody")}
          </EmptyState>
        </div>
      )}
      <ul className="grid gap-3 sm:grid-cols-2">
        {events.data?.map((ev) => (
          <li key={ev.id}>
            <Link to={`/events/${ev.id}/${ev.planVersion ? "live" : "guests"}`} className="block rounded-2xl bg-white p-5 shadow-sm transition-shadow hover:shadow-md">
              <p className="font-display text-xl font-semibold text-maroon">{ev.name}</p>
              <p className="text-gray-700">{ev.venue.name}</p>
              <p className="mt-2 text-sm text-gray-600">
                {new Date(`${ev.date}T00:00:00`).toLocaleDateString(locale, { day: "numeric", month: "long", year: "numeric" })}
                {", "}
                {t("events.summary", { tables: ev.venue.tables.length, plan: ev.planVersion ? t("events.planVersion", { n: ev.planVersion }) : t("events.noPlan") })}
              </p>
            </Link>
          </li>
        ))}
      </ul>

      <Dialog open={open} onClose={() => setOpen(false)} title={t("events.new")}>
        <form onSubmit={submit} className="space-y-4">
          <Input label={t("events.name")} value={name} onChange={(e) => setName(e.target.value)} placeholder="Sharma–Verma Wedding" required autoFocus />
          <Input label={t("events.date")} type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
          <Select
            label={t("events.template")} value={templateId || templates.data?.[0]?.id || ""} onChange={(e) => setTemplateId(e.target.value)}
            options={(templates.data ?? []).map((tpl) => ({ value: tpl.id, label: t("events.templateOption", { name: tpl.name, n: tpl.tables }) }))}
          />
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
            <Button type="submit" loading={create.isPending} disabled={!name.trim() || !templates.data?.length}>{t("events.create")}</Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
