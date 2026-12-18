import { PageHeader } from '@/components/PageHeader'
import { ProductMatchingModule } from '@/modules/connectors/ProductMatchingModule'

export function ProductMatchingPage() {
  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-hidden">
      <PageHeader
        eyebrow="Phase 8 · Entity Resolution"
        title="Cross-Source Product Matching Review"
        description="Audit GTIN, brand, SKU, and specification equivalence candidates alongside cross-source conflicts before approving unified product matches."
      />
      <ProductMatchingModule />
    </div>
  )
}
