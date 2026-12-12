"""Loading the input files into the fact store."""

from .load import IngestReport, load_batch

__all__ = ["load_batch", "IngestReport"]
