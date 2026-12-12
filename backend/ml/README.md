# backend/ml — Pipeline ML alternativo (en construcción)

Arquitectura nueva de ML organizada en `data/`, `features/`, `feedback/`,
`registry/` y `serving/`.

**Estado:** pipeline alternativo en construcción; producción usa
`backend/intelligence/ml_filter.py` (`EntryQualityModel`, `FEATURE_NAMES`,
`build_feature_frame`). El modelo ML operativo NO está aprobado para filtrar
(`approved_for_filter=False`) — abstiene fail-open.

No consolidar código entre ambos hasta que el pipeline nuevo esté validado.
