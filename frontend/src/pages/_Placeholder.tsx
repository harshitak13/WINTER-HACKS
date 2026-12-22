import { EmptyState } from "@/components/ui";
import { useLang } from "@/i18n";

/** Shown until the page's owner replaces the file that re-exports this. */
export default function Placeholder({ owner, page }: { owner: string; page?: string }) {
  const { t } = useLang();
  return (
    <div className="p-4">
      <div className="rounded-2xl border-2 border-dashed border-maroon/25 bg-white">
        <EmptyState icon="🪔" title={page ? t("placeholder.titlePage", { page }) : t("placeholder.title")}>
          {t("placeholder.owner", { owner })}
        </EmptyState>
      </div>
    </div>
  );
}
