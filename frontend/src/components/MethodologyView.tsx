const methodology = [
  {
    number: '01',
    title: 'Sentinel-2 observations',
    source: 'COPERNICUS/S2_SR_HARMONIZED',
    description:
      'Surface reflectance observations are filtered to each selected period and area of interest. Sentinel-2 scene classification is used to mask cloud, cirrus, shadow, snow and other invalid pixels before a median composite is generated.',
  },
  {
    number: '02',
    title: 'Vegetation and surface indices',
    source: 'NDVI · NDBI · NDMI',
    description:
      'Normalized Difference Vegetation Index, Normalized Difference Built-up Index and Normalized Difference Moisture Index are calculated from Sentinel-2 bands. Period summaries report valid-pixel statistics; they are measurements, not land-cover classifications.',
  },
  {
    number: '03',
    title: 'Dynamic World land cover',
    source: 'GOOGLE/DYNAMICWORLD/V1',
    description:
      'Dynamic World provides per-pixel class probabilities and labels. Low top-class-probability observations can be excluded. Probability-weighted areas summarize model outputs and must not be interpreted as calibrated accuracy or hard-classified ground truth.',
  },
  {
    number: '04',
    title: 'Change screening',
    source: 'Multi-temporal comparison',
    description:
      'Vegetation and built-up signals combine index differences with Dynamic World probability changes and configurable persistence criteria. Evidence strength is an ordinal checklist of supporting data conditions, not a statistical probability.',
  },
  {
    number: '05',
    title: 'Area and data quality',
    source: 'Equal-area measurement grid',
    description:
      'Change areas are measured with pixel area on the configured equal-area grid. Reports include observation counts, dates, scene cloud metadata, valid coverage and warnings so users can judge whether a comparison is usable.',
  },
]

export function MethodologyView() {
  return (
    <>
      <header className="page-section-heading">
        <p className="eyebrow">METHOD & PROVENANCE</p>
        <h1>How to read the evidence</h1>
        <p>
          TerraScope AI compares satellite observations and model outputs to
          identify where environmental conditions may have changed.
        </p>
      </header>

      <section className="methodology-note">
        <span className="methodology-note-mark" aria-hidden="true">i</span>
        <p>
          Satellite observations show surface conditions. They do not prove
          deforestation, intent, or what caused a change, and they cannot
          establish that climate change caused a local event.
        </p>
      </section>

      <div className="methodology-list">
        {methodology.map((item) => (
          <article className="methodology-row" key={item.number}>
            <span className="methodology-number">{item.number}</span>
            <div>
              <div className="methodology-row-heading">
                <h2>{item.title}</h2>
                <span>{item.source}</span>
              </div>
              <p>{item.description}</p>
            </div>
          </article>
        ))}
      </div>

      <section className="methodology-sources">
        <h2>Data sources</h2>
        <dl>
          <div>
            <dt>Sentinel-2 SR Harmonized</dt>
            <dd>Copernicus / European Space Agency, accessed through Google Earth Engine.</dd>
          </div>
          <div>
            <dt>Dynamic World</dt>
            <dd>Google, National Geographic Society and World Resources Institute, derived from Sentinel-2.</dd>
          </div>
          <div>
            <dt>Basemap</dt>
            <dd>OpenStreetMap contributors. Network access is required to load map tiles.</dd>
          </div>
        </dl>
      </section>
    </>
  )
}
