import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List

from .exceptions import InvalidTesterAssignmentError
from .models import TestCase, TesterAssignment

MIN_TESTERS = 2  # con un solo tester no tiene sentido repartir
MAX_NAME_LENGTH = 40

# Mismos caracteres que los generadores de archivos reemplazan por "_" en nombres de archivo/carpeta.
_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


@dataclass(frozen=True)
class ResolvedNames:
    names: List[str]
    warnings: List[str]


def _file_key(name: str) -> str:
    """Identidad del nombre una vez convertido en archivo (Windows no distingue mayúsculas)."""
    return _INVALID_FILENAME_CHARS.sub("_", name).strip().casefold()


def _quote(names: List[str]) -> str:
    return ", ".join(f"«{n}»" for n in names)


def resolve_names(tester_names: List[str]) -> ResolvedNames:
    """Valida los nombres y numera los repetidos ("Ana" y "Ana" -> "Ana 1" y "Ana 2").

    Se consideran repetidos los nombres idénticos y también los que producirían el mismo
    archivo (distinto uso de mayúsculas, o caracteres no válidos como en "A/B" y "A:B"),
    porque de lo contrario un ZIP traería dos entradas con el mismo nombre y un tester
    perdería sus casos al descomprimir. Devuelve los nombres finales y los avisos.
    """
    if len(tester_names) < MIN_TESTERS:
        raise InvalidTesterAssignmentError(
            f"Debes indicar al menos {MIN_TESTERS} testers para repartir los casos."
        )
    names = [name.strip() for name in tester_names]
    if any(not name for name in names):
        raise InvalidTesterAssignmentError("Todos los testers deben tener nombre.")
    too_long = [name for name in names if len(name) > MAX_NAME_LENGTH]
    if too_long:
        raise InvalidTesterAssignmentError(
            f"El nombre «{too_long[0][:MAX_NAME_LENGTH]}…» supera el máximo de "
            f"{MAX_NAME_LENGTH} caracteres."
        )

    groups: Dict[str, List[int]] = defaultdict(list)
    for index, name in enumerate(names):
        groups[_file_key(name)].append(index)

    used = {key for key, members in groups.items() if len(members) == 1}
    final = list(names)
    warnings: List[str] = []
    for members in (m for m in groups.values() if len(m) > 1):
        counter = 0
        for index in members:
            while True:
                counter += 1
                suffix = f" {counter}"
                candidate = names[index][: MAX_NAME_LENGTH - len(suffix)].rstrip() + suffix
                if _file_key(candidate) not in used:
                    break
            used.add(_file_key(candidate))
            final[index] = candidate

        originals = [names[i] for i in members]
        shown = f"«{originals[0]}» ×{len(originals)}" if len(set(originals)) == 1 else _quote(originals)
        warnings.append(
            f"Nombres repetidos o que generarían el mismo archivo ({shown}): "
            f"se renombraron como {_quote([final[i] for i in members])}."
        )
    return ResolvedNames(names=final, warnings=warnings)


class TesterAssigner:
    def assign(self, test_cases: List[TestCase], tester_names: List[str]) -> List[TesterAssignment]:
        names = resolve_names(tester_names).names
        total_cases = len(test_cases)
        total_testers = len(names)

        if total_testers > total_cases:
            raise InvalidTesterAssignmentError(
                f"Testers ({total_testers}) no puede ser mayor que casos ({total_cases})."
            )

        base_size, remainder = divmod(total_cases, total_testers)
        assignments: List[TesterAssignment] = []
        start = 0
        for index, name in enumerate(names):
            size = base_size + (1 if index < remainder else 0)
            end = start + size
            assignments.append(TesterAssignment(tester_name=name, test_cases=test_cases[start:end]))
            start = end
        return assignments
