from netCDF4 import Dataset
import math


def get_plottable_variables(dataset_path: str) -> list[str]:
    plottable_vars = []

    with Dataset(dataset_path, "r", "NETCDF4") as dataset:
        for var, data in dataset.variables.items():
            if len(data.shape) >= 2:
                plottable_vars.append(var)

    return plottable_vars


def get_dimensions(dataset_path: str, variable: str) -> list[str]:
    with Dataset(dataset_path, "r", "NETCDF4") as dataset:
        return list(dataset.variables[variable].dimensions)


def get_dimension_size(dataset_path: str, dimension: str) -> int:
    with Dataset(dataset_path, "r", "NETCDF4") as dataset:
        return len(dataset.dimensions[dimension])


def get_changed_model_consts(dataset_path: str) -> dict[str, str]:
    changed_vars = {}

    with Dataset(dataset_path, "r", "NETCDF4") as dataset:
        interp_list = []
        for var in dataset.variables:
            if dataset[var].variable_type=="constant":
                keepGoing = True
                val = 0
                limit = len(dataset[var])
                add_to_interp_list = False
                while(keepGoing):
                    if dataset[var][val] != dataset[var][val+1]:
                        add_to_interp_list = True
                        keepGoing = False
                    if val+1 == limit-1:
                        keepGoing = False
                    val += 1
                if add_to_interp_list:
                    interp_list.append(dataset[var].name)
        if not interp_list:
            raise SamplingValidationError('no constant varies across samples')
        #validate that the constants that change are proportional to each other
        for var in interp_list:
            values = list(dataset[var])
            length = len(values)
            first, last = values[0], values[-1]
            step = (last-first)/(length-1)
            #scale tolerance to numbers, so it works with really small and large numbers
            scale = max(abs(first), abs(last), abs(last-first)) or 1.0
            tolerance = 1e-9*scale
            if not all(math.isclose(x, first+i*step, rel_tol=0, abs_tol=tolerance) for i, x in enumerate(values)):
                raise SamplingValidationError(f'values for {var} were not created using order sampling')
            #create the label for each var relevant to the sample index dimension
            #TODO limit how the fraction is presented
            if dataset[var][0] == 0:
                changed_vars.update({var: f"{(dataset[var][-1]-dataset[var][0])/(len(dataset[var])-1)}x"})
            else:
                changed_vars.update({var: f"{dataset[var][0]}+{(dataset[var][-1]-dataset[var][0])/(len(dataset[var])-1)}x"})

    return changed_vars

class SamplingValidationError(ValueError):
    """The dataset's constants weren't produced the way the grapher expects"""