import { Pencil } from "lucide-react";
import type { AssetResponse } from "@/api/schema";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { formatDateTime } from "@/lib/format";
import { assetTypeLabel } from "../lib/asset-types";
import { AssetOwnership } from "./asset-ownership";

type AssetSheetProps = {
  asset: AssetResponse;
  canWrite: boolean;
  onClose: () => void;
  onEdit: (asset: AssetResponse) => void;
};

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{label}</dt>
      <dd className="mt-1 text-sm break-all">{value}</dd>
    </div>
  );
}

/** Ficha rápida del activo encima del inventario, con su estado de propiedad. */
export function AssetSheet({ asset, canWrite, onClose, onEdit }: AssetSheetProps) {
  return (
    <Sheet
      open
      onClose={onClose}
      title={asset.value}
      description={assetTypeLabel(asset.type)}
      footer={
        canWrite && (
          <Button variant="outline" size="sm" onClick={() => onEdit(asset)}>
            <Pencil aria-hidden="true" />
            Editar activo
          </Button>
        )
      }
    >
      <dl className="grid gap-4 rounded-lg border border-border p-4 sm:grid-cols-2">
        <Fact label="Alta" value={formatDateTime(asset.created_at)} />
        <Fact label="Actualizado" value={formatDateTime(asset.updated_at)} />
      </dl>
      <section aria-labelledby="asset-sheet-ownership" className="space-y-3">
        <h3 id="asset-sheet-ownership" className="text-lg font-semibold">
          Propiedad
        </h3>
        <p className="text-sm text-muted-foreground">
          Solo se escanean activos cuya propiedad está verificada.
        </p>
        <AssetOwnership asset={asset} canWrite={canWrite} />
      </section>
    </Sheet>
  );
}
