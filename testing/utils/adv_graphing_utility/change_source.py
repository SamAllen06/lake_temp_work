"""Reads the output of an analysis plugin to find which output variables changed, and where.

Two plugins are supported:
- Change Detection writes outputs.txt, a list of the output variables that changed somewhere in
  the sample group. It says nothing about where, so every index of a fixed dimension is graphed.
- Differences writes one folder per sample (named 1..N for sample_index 0..N-1). Each folder holds
  a <variable>.nc file for every output that differs from the reference run, with one row per
  differing point and a <dimension>_index variable for each of the output's dimensions other than
  sample_index. Only the fixed-dimension indices where a difference was recorded are graphed.
"""
import itertools
from pathlib import Path

from netCDF4 import Dataset
import numpy as np


class AnalysisOutputError(ValueError):
    """The analysis plugin's output doesn't match the NetCDF4 output it should describe"""


class ChangeDetectionSource:
    def __init__(self, outputs_path: Path):
        with open(outputs_path, "r") as file:
            self._changed_vars = [line.strip() for line in file if line.strip()]

    def changed_vars(self) -> list[str]:
        return list(self._changed_vars)

    def fixed_combos(self, var: str, positions: list[int], shape: tuple[int, ...]) -> list[tuple[int, ...]]:
        """Every combination of indices along the dimensions at `positions`."""
        return list(itertools.product(*(range(shape[p]) for p in positions)))


class DifferencesSource:
    def __init__(self, differences_dir: Path, dataset: Dataset):
        n_samples = len(dataset.dimensions['sample_index'])
        folder_nums = sorted(int(p.name) for p in differences_dir.iterdir() if p.is_dir() and p.name.isdigit())
        if folder_nums != list(range(1, n_samples + 1)):
            raise AnalysisOutputError(
                f'{differences_dir} should hold one folder per sample, named 1 to {n_samples}, '
                f'but holds {folder_nums or "none"}'
            )

        point_arrays: dict[str, list[np.ndarray]] = {}
        for folder_num in folder_nums:
            sample = folder_num - 1
            for file_path in sorted(differences_dir.joinpath(str(folder_num)).glob('*.nc')):
                var = file_path.stem
                points = _read_points(file_path, var, sample, dataset)
                if points is not None:
                    point_arrays.setdefault(var, []).append(points)

        # one row per changed point: (sample_index, then the variable's other dimension indices)
        self._points = {var: np.unique(np.concatenate(arrays), axis=0) for var, arrays in point_arrays.items()}

    def changed_vars(self) -> list[str]:
        return sorted(self._points)

    def fixed_combos(self, var: str, positions: list[int], shape: tuple[int, ...]) -> list[tuple[int, ...]]:
        """The combinations of indices along the dimensions at `positions` where a difference was recorded."""
        if var not in self._points:
            return []
        combos = np.unique(self._points[var][:, positions], axis=0)
        return [tuple(int(i) for i in combo) for combo in combos]


def _read_points(file_path: Path, var: str, sample: int, dataset: Dataset) -> np.ndarray | None:
    where = f'{file_path.parent.name}/{file_path.name}'
    if var not in dataset.variables:
        raise AnalysisOutputError(f'{where} names a variable that is not in the NetCDF4 output')
    group_var = dataset[var]
    dims = group_var.dimensions
    if dims[0] != 'sample_index':
        raise AnalysisOutputError(f'{var} has no sample_index dimension in the NetCDF4 output')

    with Dataset(file_path, 'r', 'NETCDF4') as diff_ds:
        expected = [f'{dim}_index' for dim in dims[1:]]
        found = [name for name in diff_ds.variables if name.endswith('_index')]
        if sorted(found) != sorted(expected):
            raise AnalysisOutputError(
                f'{where} has index variables {found}, but {var} in the NetCDF4 output needs {expected}'
            )
        n = len(diff_ds.dimensions['diff_index'])
        if n == 0:
            return None
        columns = [np.full(n, sample, dtype=np.int64)]
        columns += [np.asarray(diff_ds[name][:], dtype=np.int64) for name in expected]
        points = np.column_stack(columns)

        for axis, size in enumerate(group_var.shape):
            if points[:, axis].min() < 0 or points[:, axis].max() >= size:
                raise AnalysisOutputError(f'{where} has a {dims[axis]} index outside 0-{size - 1}')

        # check the folder-to-sample mapping: the first differing point's test value must be this
        # sample's value in the NetCDF4 output
        first = tuple(int(i) for i in points[0])
        group_value = group_var[first]
        test_value = diff_ds['test'][0]
        if not (np.ma.is_masked(group_value) or np.ma.is_masked(test_value)):
            if not np.isclose(float(group_value), float(test_value), rtol=1e-9, atol=0):
                raise AnalysisOutputError(
                    f'{where} does not match sample_index {sample} of the NetCDF4 output '
                    f'(test value {test_value}, NetCDF4 output value {group_value}). '
                    f'Check that both come from the same sample group.'
                )
    return points
