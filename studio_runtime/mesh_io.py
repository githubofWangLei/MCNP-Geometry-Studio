"""Lossless VTP codec used by workers, the local cache, and portable state.

The wire format remains VTK XML PolyData. Existing archives and worker payloads
remain readable; no resampling, unit conversion or array casting occurs here.
"""
from pathlib import Path


def encode(mesh, path=None, *, appended=False, compression_level=1):
    from vtkmodules.vtkIOXML import vtkXMLPolyDataWriter
    writer = vtkXMLPolyDataWriter()
    writer.SetInputData(mesh)
    if appended:
        writer.SetDataModeToAppended()
    else:
        writer.SetDataModeToBinary()
    writer.SetCompressionLevel(compression_level)
    if path is None:
        writer.SetWriteToOutputString(True)
    else:
        writer.SetFileName(str(path))
    if not writer.Write() or writer.GetErrorCode():
        raise OSError('网格序列化失败')
    return writer.GetOutputString() if path is None else path


def decode(data):
    import pyvista as pv
    from vtkmodules.vtkIOXML import vtkXMLPolyDataReader
    reader = vtkXMLPolyDataReader()
    if isinstance(data, Path):
        reader.SetFileName(str(data))
    else:
        reader.SetReadFromInputString(True)
        reader.SetInputString(data)
    reader.Update()
    result = pv.wrap(reader.GetOutput())
    if reader.GetErrorCode() or not result.n_points:
        raise ValueError('网格数据损坏')
    return result
