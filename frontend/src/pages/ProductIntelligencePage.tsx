import { PageHeader } from '@/components/PageHeader'
import { ProductsModule } from '@/modules/products/ProductsModule'

export function ProductIntelligencePage() {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence Module"
        title="Product Intelligence"
        description="Assortment benchmarking, SKU metadata, and catalog coverage across competing brands."
      />
      <ProductsModule />
    </div>
  )
}
