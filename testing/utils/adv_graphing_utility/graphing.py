import matplotlib
try:
    matplotlib.use('TkAgg')
except ImportError:
    pass
import matplotlib.pyplot as plt
from netCDF4 import Dataset
import numpy as np
import numpy.typing as npt

from graph_data import AxisInfo, GraphData
from pathlib import Path
from matplotlib.ticker import MaxNLocator


def graph(
    dir_path: Path,
    skipped_file: Path,
    location_if_skipped: str, 
    dataset: Dataset, 
    data: GraphData,
    elevation: int, 
    azimuth: int, 
    roll: int, 
    preview: bool
):
    var_data = _get_var_data(data, dataset)

    x_axis_values, x_axis_name = _get_axis_values(data.x_axis)#, dataset)
    y_axis_values, y_axis_name = _get_axis_values(data.y_axis)#, dataset)

    x_data, y_data = np.meshgrid(x_axis_values, y_axis_values)

    x_line_int = data.x_axis.dim_range.step
    y_line_int = data.y_axis.dim_range.step

    if not dir_path.parent.exists():
        dir_path.parent.mkdir(parents=True)
    cropped = _crop_to_data(x_data, y_data, var_data)
    if cropped is None:
        with open(skipped_file, 'a') as file:
            file.write(location_if_skipped+"\n")
        return
    x_data, y_data, var_data = cropped

    fig, ax = plt.subplots(subplot_kw={"projection": "3d"})
    # ax.plot_wireframe(x_data, y_data, var_data.filled(np.nan) if type(var_data)==np.ma.MaskedArray else var_data, rstride=x_line_int, cstride=y_line_int) <- original
    # ax.plot_wireframe(x_data, y_data, var_data.filled(np.nan) if type(var_data)==np.ma.MaskedArray else var_data, rstride=y_line_int, cstride=x_line_int) <- suggested change on its own
    if np.issubdtype(var_data.dtype, np.integer):
        var_data = np.ma.masked_equal(var_data, np.iinfo(var_data.dtype).max)
    z_data = var_data.astype(float).filled(np.nan)
    ax.plot_wireframe(x_data, y_data, z_data, rstride=1, cstride=1) # <- suggested after fixing step being dropped
    ax.set_xlabel(x_axis_name)
    ax.set_ylabel(y_axis_name)
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_locator(MaxNLocator(integer=True, steps=[1, 2, 5, 10]))
    fig.canvas.draw() # the multiplier text is only computed at draw time
    offset = ax.zaxis.get_offset_text().get_text()
    ax.zaxis.get_offset_text().set_visible(False)
    # ax.zaxis.get_major_formattor().set_useOffset(False) # only if matplotlib shows number to add rather than multiply
    ax.set_zlabel(f'{data.var_name} ({offset})' if offset else data.var_name)
    ax.set_zlabel(data.var_name)

    ax.view_init(elevation, azimuth, roll)

    if not dir_path.exists():
        dir_path.mkdir(parents=True)
    fig.savefig(str(dir_path)+f'/e{elevation}a{azimuth}r{roll}.png')

    if preview:
        plt.show()

    plt.close(fig)

def _crop_to_data(x_data, y_data, z):
    mask = np.ma.getmaskarray(z)
    cols = np.flatnonzero(~mask.all(axis=0))
    rows = np.flatnonzero(~mask.all(axis=1))
    if cols.size == 0:
        return None
    r = slice(rows[0], rows[-1] + 1)
    c = slice(cols[0], cols[-1] + 1)
    return x_data[r,c], y_data[r,c], z[r,c]


# def _verify_graph_data_usable(data: GraphData, dataset: Dataset) -> None:
#     if data.var_name not in dataset.variables:
#         raise ValueError(f"Variable {data.var_name} not in dataset")
#     if data.x_axis.dim_name not in dataset.variables[data.var_name].dimensions:
#         raise ValueError(f"X Axis dimension {data.x_axis.dim_name} not in dataset")
#     if data.y_axis.dim_name not in dataset.variables[data.var_name].dimensions:
#         raise ValueError(f"Y Axis dimension {data.x_axis.dim_name} not in dataset")

#     for fixed_dim in data.fixed_dims:
#         if fixed_dim.name not in dataset.variables[data.var_name].dimensions:
#             raise ValueError(f"Fixed dimension {fixed_dim.name} not in dataset")


def _get_var_data(data: GraphData, dataset: Dataset) -> npt.NDArray:
    variable = dataset.variables[data.var_name]
    dimension_order = variable.dimensions

    slices = {}

    slices[data.x_axis.dim_name if data.x_axis.dim_name in dimension_order else data.x_axis.mapped_var_name] = slice(
        data.x_axis.dim_range.start,
        data.x_axis.dim_range.stop,
        data.x_axis.dim_range.step

    )
    slices[data.y_axis.dim_name if data.y_axis.dim_name in dimension_order else data.y_axis.mapped_var_name] = slice(
        data.y_axis.dim_range.start,
        data.y_axis.dim_range.stop,
        data.y_axis.dim_range.step
    )

    for fixed_dim in data.fixed_dims:
        if fixed_dim.name in dimension_order:
            slices[fixed_dim.name] = fixed_dim.value
        else:
            slices[fixed_dim.mapped_dim_name] = fixed_dim.value

    full_slice = []
    transpose_flag = False
    for name in dimension_order:
        full_slice.append(slices[name])

    # Transpose if the x axis follows the y axis
    x_axis_dim_name = data.x_axis.dim_name if data.x_axis.dim_name in dimension_order else data.x_axis.mapped_var_name
    y_axis_dim_name = data.y_axis.dim_name if data.y_axis.dim_name in dimension_order else data.y_axis.mapped_var_name
    if dimension_order.index(x_axis_dim_name) < dimension_order.index(y_axis_dim_name):
        transpose_flag = True

    array = variable[tuple(full_slice)]
    if transpose_flag:
        return array.T
    
    return array


# Returns (data, display_name)
# def _get_axis_values(axis: AxisInfo, dataset: Dataset) -> tuple[npt.NDArray, str]:
#     axis_slice = slice(axis.dim_range.start, axis.dim_range.stop, axis.dim_range.step)
#     if axis.dim_name == 'sample_index':
#         mapped_var = dataset.variables[list(axis.mapped_var_name.keys())[0]]
#         mapped_var_name = ', '.join(key+' = '+value for key, value in axis.mapped_var_name.items()) 
#         name = f"{axis.dim_name} ({mapped_var_name})"
#         sample_index_array = range(0, len(mapped_var[axis_slice]))
#         return sample_index_array, name

#     # elif axis.mapped_var_name and axis.dim_name != 'time':
#     #     mapped_var = dataset.variables[list(axis.mapped_var_name.keys())[0]]
#     #     name = f"{axis.dim_name} ({axis.mapped_var_name})"
#     #     return mapped_var[axis_slice], name

#     return np.arange(axis_slice.start, axis_slice.stop, axis_slice.step), axis.dim_name

def _get_axis_values(axis: AxisInfo) -> tuple[npt.NDArray, str]:
    # values = np.arange(axis.dim_range.start, axis.dim_range.stop)
    values = np.asarray(axis.dim_range)
    if axis.dim_name == 'sample_index':
        consts = ', '.join(f'{k} = {v}' for k, v in axis.mapped_var_name.items())
        return values, f"{axis.dim_name} ({consts})"
    return values, axis.dim_name