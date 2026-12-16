from netCDF4 import Dataset
import numpy as np

from collections import namedtuple
import graphing as graphing
from graph_data import AxisInfo, FixedDimension, GraphData
import dataset_operations as ds_op
from change_source import AnalysisOutputError, ChangeDetectionSource, DifferencesSource
from pathlib import Path
import argparse

dim_index_dict = {
    'sample_index': 0,
    'time': 1,
    'layer': -2,
    'subgrid_level': -1
}


def str2bool(v):
    if isinstance(v, bool):
        return v
    if v.lower() in ('yes', 'true', 't', 'y', '1'):
        return True
    elif v.lower() in ('no', 'false', 'f', 'n', '0'):
        return False
    else:
        raise argparse.ArgumentTypeError('Boolean value expected.')


def is_index_assignment_valid(
    arg,
    upper_bound,
) -> bool:
    if -1 not in arg:
        for index in arg:
            if index >= upper_bound or index < 0:
                return False
    return True


def is_dim_assignment_valid(
    length,
    dim,
    layer_str
) -> bool:
    if length == 4:
        return True
    else:
        return dim != layer_str


def read_path() -> list:
    axis_options = ['sample_index', 'time', 'subgrid_level', 'layer']

    Paths = namedtuple("Paths", ["netcdf4_output", "analysis_output", "graphing_output_dir"])
    Dim_Args = namedtuple("Dim_Args", ["x_axis", "y_axis", "fixed_1", "fixed_2"])
    Indexing_Args = namedtuple("Indexing_Args", ["indices_1", "indices_2"])
    Perspective_Args = namedtuple("Perspective_Args", ["elevation", "azimuth", "roll"])
    Misc_Args = namedtuple("Misc_Args", ["output_vars", "preview", "confirm"])


    parser = argparse.ArgumentParser(prog="adv_graphing_utility", description="Visualizes the effects of model constants on model outputs using 3D graphs", formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument('netcdf4_output', help='the path to the NetCDF file produced by the NetCDF4 Output Analysis Plugin')
    parser.add_argument('analysis_output', help='either the "outputs.txt" file produced by the Change Detection Analysis Plugin (graphs every index of the fixed dimensions), or the folder produced by the Differences Analysis Plugin for the same sample group, holding one numbered folder per sample (graphs only the fixed-dimension indices where an output differs from the reference)')
    parser.add_argument('graphing_output_dir', help='the directory in which to save all graphing output')

    dimensions = parser.add_argument_group(title='dimension arguments', description='optional arguments for assigning dimensions to the x- and y-axes and which to hold fixed')
    dimensions.add_argument('-x', '--x_axis', type=str, choices=axis_options, help='which dimension to map to the x-axis', default=axis_options[0])
    dimensions.add_argument('-y', '--y_axis', type=str, choices=axis_options, help='which dimension to map to the y-axis', default=axis_options[1])
    dimensions.add_argument('-f', '--fixed_1', type=str, choices=axis_options, help='which dimension to use as the first fixed dimension', default=axis_options[2])
    dimensions.add_argument('-F', '--fixed_2', type=str, choices=axis_options, help='which dimenion to use as the second fixed dimension', default=axis_options[3])

    dim_indices = parser.add_argument_group(title='dimension indexing arguments', description='optional arguments for graphing only certain indices of the fixed dimensions (-1 graphs all indices)')
    dim_indices.add_argument('-i', '--indices_1', type=int, nargs='+', help='which index/indices to graph the first fixed dimension at', default=[-1])
    dim_indices.add_argument('-I', '--indices_2', type=int, nargs='+', help='which index/indices to graph the second fixed dimension at', default=[-1])

    perspective = parser.add_argument_group(title='perspective arguments', description='optional arguments for graphing from specific perspectives')
    perspective.add_argument("-e", '--elevation', type=int, nargs='+', help='elevation angle(s) from which to view each graph', default=[20])
    perspective.add_argument("-a", '--azimuth', type=int, nargs='+', help='azimuth angle(s) from which to view each graph', default=[30, 120, 210, 300])
    perspective.add_argument("-r", '--roll', type=int, nargs='+', help='roll angle(s) from which to view each graph', default=[0])

    misc = parser.add_argument_group(title='miscellaneous arguments', description='other optional arguments')
    misc.add_argument('-o', '--output_vars', type=str, nargs='+', help='which output variable(s)s to graph', default=['all_changed'])
    misc.add_argument('-p', '--preview', type=str2bool, nargs='?', const=True, help='preview each graph before saving it', default=False)
    misc.add_argument('-c', '--confirm', type=str2bool, nargs='?', const=True, help='calculate the number of graphs that will be produced and ask for user confirmation before saving them', default=True)

    args = parser.parse_args()

    # validate axis arguments
    dims = [args.x_axis, args.y_axis, args.fixed_1, args.fixed_2]
    dim_names = ['x_axis', 'y_axis', 'fixed_1', 'fixed_2']
    i=0
    while i<4:
        j=i+1
        while j<4:
            if dims[i] == dims[j]:
                parser.error(f'{dim_names[i]} and {dim_names[j]} cannot be assigned the same dimension ({dims[i]})')
            j+=1
        i+=1

    if not Path(args.netcdf4_output).exists():
        parser.error(f"{args.netcdf4_output} is not a valid path")
    analysis_output = Path(args.analysis_output)
    if not analysis_output.exists():
        parser.error(f"{args.analysis_output} is not a valid path")

    second_fixed_dim_index_unused = args.indices_2 != [-1]

    with Dataset(Path(args.netcdf4_output), "r", "NETCDF4") as dataset:
        if len(dataset.dimensions['sample_index']) < 2:
            parser.error("dataset must have more than one sample")

        # a file is Change Detection's outputs.txt, a folder is the Differences plugin's output
        try:
            if analysis_output.is_dir():
                source = DifferencesSource(analysis_output, dataset)
            else:
                source = ChangeDetectionSource(analysis_output)
        except AnalysisOutputError as e:
            parser.error(str(e))

        dim_string_dict = {args.x_axis: 'X axis', args.y_axis: 'Y axis', args.fixed_1: 'first fixed dimension'}
        # validate output var arguments
        vars_to_check = []
        for arg_var in args.output_vars:
            if arg_var != 'all_changed':
                valid = False
                for var in dataset.variables:
                    if arg_var == var and dataset[var].variable_type == 'output':
                        valid = True
                if not valid:
                    parser.error(f'{arg_var} is not a valid output variable')
                vars_to_check.append(arg_var)
        if 'all_changed' in args.output_vars:
            for changed_var in source.changed_vars():
                if changed_var not in dataset.variables:
                    parser.error(f'{changed_var}, listed in {args.analysis_output}, is not in {args.netcdf4_output}')
                vars_to_check.append(changed_var)
        for var in vars_to_check:
            # validate axis assignments
            shape = dataset[var].shape
            for key, value in dim_string_dict.items():
                if not is_dim_assignment_valid(len(shape), key, axis_options[3]):
                    parser.error(f'layer assigned to {value} for output variable ({var}) with no layer dimension')
            # validate index assignments
            upper_bound = shape[dim_index_dict[args.fixed_1]]
            if not is_index_assignment_valid(args.indices_1, upper_bound):
                parser.error(f'index ({args.indices_1[0]}) assigned to fixed_1 ({args.fixed_1}) for output variable ({var}) is outside the boundaries for that dimension (0-{upper_bound-1})')
            if len(shape) == 4:
                upper_bound = shape[dim_index_dict[args.fixed_2]]
                if not is_index_assignment_valid(args.indices_2, upper_bound):
                    parser.error(f'index ({args.indices_2[0]}) assigned to fixed_2 ({args.fixed_2}) for output variable ({var}) is outside the boundaries for that dimension (0-{upper_bound-1})')
                second_fixed_dim_index_unused = False

    if second_fixed_dim_index_unused:
        parser.error(f'Value given to 2nd fixed dimension index but no variables require a 2nd fixed dimension')

    #validate changed_model_constants
    try: changed_model_consts = ds_op.get_changed_model_consts(args.netcdf4_output)
    except ds_op.SamplingValidationError as e:
        parser.error(str(e))

    return [Paths(
        Path(args.netcdf4_output),
        analysis_output,
        Path(args.graphing_output_dir)
    ), Dim_Args(
        str(args.x_axis),
        str(args.y_axis),
        str(args.fixed_1),
        str(args.fixed_2)
    ), Indexing_Args(
        list(dict.fromkeys(args.indices_1)),
        list(dict.fromkeys(args.indices_2))
    ), Perspective_Args(
        list(dict.fromkeys(args.elevation)),
        list(dict.fromkeys(args.azimuth)),
        list(dict.fromkeys(args.roll))
    ), Misc_Args(
        list(dict.fromkeys(args.output_vars)),
        bool(args.preview),
        bool(args.confirm)
    ), changed_model_consts, source]


def convert_size(size) -> tuple[float, str]:
    if size >= 1:
        size_unit = "Gigabytes"
    elif size >= 1E-3:
        size *= 1E3
        size_unit = "Megabytes"
    elif size >= 1E-6:
        size *= 1E6
        size_unit = "Kilobytes"
    else:
        size *= 1E9
        size_unit = "Bytes"
    return size, size_unit


def convert_time(time) -> tuple[float, str]:
    if time >= 60:
        time /= 60;
        time_unit = "minutes"
    else:
        time_unit = "seconds"
    return time, time_unit


def is_user_confirmed(graph_num: int, masked_num: int) -> bool:
    space_per_graph = 0.0000812 #GB
    size, size_unit = convert_size(graph_num*space_per_graph)
    time_per_graph = 0.0878348 #seconds
    time, time_unit = convert_time(graph_num*time_per_graph)
    masked_note = f"Another {masked_num} contain only masked data and will be skipped. " if masked_num else ""
    confirmation = input("Your current presets will save %i graphs. This will be an estimated %.2f %s and take approximately %.2f %s. %sIf you would like to continue, enter y or yes: " % (graph_num, size, size_unit, time, time_unit, masked_note))
    if confirmation == 'y' or confirmation == 'yes':
        return True
    else:
        return False

def fixed_index_combos(source, var: str, shape: tuple, dim_args, indexing_args) -> list[tuple[int, ...]]:
    """The fixed-dimension indices to graph var at: one tuple per graph location, holding the
    fixed_1 index and, for variables with a layer dimension, the fixed_2 index."""
    fixed_dims = [dim_args.fixed_1]
    requested = [indexing_args.indices_1]
    if len(shape) == 4:
        fixed_dims.append(dim_args.fixed_2)
        requested.append(indexing_args.indices_2)
    positions = [dim_index_dict[dim] for dim in fixed_dims]

    changed = source.fixed_combos(var, positions, shape)
    if not changed:
        print(f'Skipping {var}: it does not differ from the reference in any sample')
        return []
    combos = [c for c in changed if all(-1 in req or i in req for i, req in zip(c, requested))]

    for k, (dim, req) in enumerate(zip(fixed_dims, requested)):
        if -1 not in req:
            not_graphed = sorted(set(req) - {c[k] for c in combos})
            if not_graphed:
                print(f'{var}: no differences from the reference at {dim} index {", ".join(map(str, not_graphed))}, so not graphed there')
    return combos


def count_combos_with_data(variable, combos: list[tuple[int, ...]], dim_args) -> int:
    """How many of the combos have at least one unmasked point, matching what graphing.graph() skips."""
    has_data = ~np.ma.getmaskarray(variable[:])
    graphed_axes = (dim_index_dict[dim_args.x_axis], dim_index_dict[dim_args.y_axis])
    has_data = has_data.any(axis=graphed_axes, keepdims=True)

    count = 0
    for combo in combos:
        # the graphed axes now have length 1, so they are always indexed at 0
        index = [0]*variable.ndim
        for dim, i in zip((dim_args.fixed_1, dim_args.fixed_2), combo):
            index[dim_index_dict[dim]] = i
        count += bool(has_data[tuple(index)])
    return count


def format_mapped_dim_name(fixed_name: str):
    if isinstance(fixed_name, dict):
        mapped_dim_name = "("
        for key, value in fixed_name.items():
            mapped_dim_name += f'{key} = {value}, '
        return mapped_dim_name[0:-2]+')'
    else:
        return str(fixed_name)

def main() -> None:
    paths, dim_args, indexing_args, perspective_args, misc_args, changed_model_consts, source = read_path()
    if not paths.graphing_output_dir.exists():
        paths.graphing_output_dir.mkdir(parents=True)

    if 'all_changed' in misc_args.output_vars:
        output_vars = set(source.changed_vars() + misc_args.output_vars)
        output_vars.remove('all_changed')
    else:
        output_vars = misc_args.output_vars

    with Dataset(paths.netcdf4_output, 'r', 'NETCDF4') as ds:
        combos_by_var = {}
        locations_with_data = 0
        for output_var in output_vars:
            combos = fixed_index_combos(source, output_var, ds[output_var].shape, dim_args, indexing_args)
            if combos:
                combos_by_var[output_var] = combos
                if misc_args.confirm:
                    locations_with_data += count_combos_with_data(ds[output_var], combos, dim_args)

    perspective_num = len(perspective_args.elevation)*len(perspective_args.azimuth)*len(perspective_args.roll)

    if misc_args.confirm:
        graph_num = perspective_num*locations_with_data
        masked_num = perspective_num*sum(len(combos) for combos in combos_by_var.values()) - graph_num
        do_graphing_loop = is_user_confirmed(graph_num, masked_num)
    else:
        do_graphing_loop = True

    if do_graphing_loop:
        with Dataset(paths.netcdf4_output, 'r', 'NETCDF4') as ds:
            for output_var, combos in combos_by_var.items():
                dim_name_dict = {
                    'sample_index': changed_model_consts,
                    'time': f"{ds['dtime_mod'][0]} seconds per timestep" if 'dtime_mod' not in changed_model_consts.keys() else "{value of dtime_mod} seconds per timestep",
                    'layer': ds[output_var].dimensions[-2] if len(ds[output_var].dimensions)==4 else None,
                    'subgrid_level': ds[output_var].dimensions[-1]
                }
                x_name = dim_name_dict[dim_args.x_axis]
                y_name = dim_name_dict[dim_args.y_axis]
                fixed_1_name = dim_name_dict[dim_args.fixed_1]
                fixed_2_name = dim_name_dict[dim_args.fixed_2]

                x_dat = AxisInfo(dim_args.x_axis, range(0, ds[output_var].shape[dim_index_dict[dim_args.x_axis]]), x_name)
                y_dat = AxisInfo(dim_args.y_axis, range(0, ds[output_var].shape[dim_index_dict[dim_args.y_axis]]), y_name)

                # one combo per graph location: (fixed_1 index,) or, with a layer dim, (fixed_1 index, fixed_2 index)
                for combo in combos:
                    fixed_dats = [FixedDimension(dim_args.fixed_1, np.array(combo[0]), format_mapped_dim_name(fixed_1_name))]
                    if len(combo) == 2:
                        fixed_dats.append(FixedDimension(dim_args.fixed_2, np.array(combo[1]), format_mapped_dim_name(fixed_2_name)))
                    locations = [f'{fixed_dat.mapped_dim_name} {fixed_dat.value}' for fixed_dat in fixed_dats]

                    dat = GraphData(output_var, x_dat, y_dat, fixed_dats)
                    skipped_file = paths.graphing_output_dir.joinpath(dat.var_name, "masked_not_graphed.txt")
                    dir_path = paths.graphing_output_dir.joinpath(dat.var_name, *locations)
                    location_if_skipped = ', '.join(locations)
                    for elevation in perspective_args.elevation:
                        for azimuth in perspective_args.azimuth:
                            for roll in perspective_args.roll:
                                graphing.graph(dir_path, skipped_file, location_if_skipped, ds, dat, elevation, azimuth, roll, misc_args.preview)


if __name__ == "__main__":
    main()
