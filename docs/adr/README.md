# ADRs — ux-compose

> **Diátaxis:** ADR · **Layer:** ux-compose
> Map: [../INDEX.md](../INDEX.md).

| ADR | Topic |
|-----|-------|
| [0001-ownership.md](0001-ownership.md) | Render vs product lifecycle |
| [0002-product-host.md](0002-product-host.md) | Product FastAPI host (Clock A). Not Cap Host: [ux-channel ADR 0009](https://github.com/bitplorer/ux-channel/blob/main/SPEC/architecture/ADR/0009-channel-cek-runtime-host-cut2.md) · [0010](https://github.com/bitplorer/ux-channel/blob/main/SPEC/architecture/ADR/0010-channel-cek-runtime-default-cut3.md) |
| [0004-clarity-and-residuals.md](0004-clarity-and-residuals.md) | One author door, attach notes, OverlayEdge |
| [0005-serve-dev-split.md](0005-serve-dev-split.md) | serve dev isolates Channel from ui reload |
| [0006-serve-dev-shared-store.md](0006-serve-dev-shared-store.md) | Channel FileStateStore; compose lifecycle only |
| [0007-actions-take-turns.md](0007-actions-take-turns.md) | The actions of one component run one after the other for each visitor |

Spec: [../reference/host.md](../reference/host.md). Ownership SSoT remains [../OWNERSHIP.md](../OWNERSHIP.md).
