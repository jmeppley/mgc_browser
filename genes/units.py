"""What the abundance values measure, for headers, tooltips and the cluster page."""

#: The abundance values are stored and shown unscaled, in these units.
ABUNDANCE_UNITS = "per-base mapped coverage per billion reads sequenced"

ABUNDANCE_HELP = {
    "abundance": f"Abundance in this sample: {ABUNDANCE_UNITS}.",
    "mean": f"Mean abundance over the samples the cluster is found in ({ABUNDANCE_UNITS}).",
    "max": f"Highest abundance in any sample ({ABUNDANCE_UNITS}).",
}
