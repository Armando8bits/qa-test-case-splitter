from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from qa_cli import (
    ArtifactManager,
    GeneratedArtifacts,
    InvalidTesterAssignmentError,
    JsonParser,
    MAX_NAME_LENGTH,
    MIN_TESTERS,
    ParsedData,
    QaArtifactError,
    TesterAssigner,
    TesterAssignment,
    resolve_names,
)
from qa_cli.logger_config import get_logger

logger = get_logger("qa_cli.main")

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR.parent / "output"  # en la raíz del proyecto


def _log_result(assignments: List[TesterAssignment], output_dir: Path, modo: str) -> None:
    reparto = ", ".join(f"{a.tester_name}={len(a.test_cases)}" for a in assignments)
    logger.info("Artefactos generados (%s) en %s. Reparto: %s", modo, output_dir, reparto)


def _print_safe(text: str) -> None:
    """Imprime sin fallar si la consola no soporta algún carácter (acentos, « », ×)."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "replace").decode(encoding))


class CliState:
    def __init__(self) -> None:
        self.parsed_data: Optional[ParsedData] = None
        self.tester_names: List[str] = []
        self.assignments: Optional[List[TesterAssignment]] = None
        self.artifacts: Optional[GeneratedArtifacts] = None
        self.json_filename: Optional[str] = None
        self.proto_filename: Optional[str] = None


def _print_header() -> None:
    print("=" * 72)
    print("Generador de Artefactos QA - CLI")
    print("=" * 72)
    print("Esta version no requiere Streamlit y usa solo la consola.")
    print("")


def _print_menu() -> None:
    print("\nMenu principal")
    print("1) Cargar y validar JSON + .proto")
    print("2) Configurar testers")
    print("3) Generar artefactos")
    print("4) Ver resumen actual")
    print("5) Salir")


def _read_option() -> str:
    return input("Selecciona una opcion [1-5]: ").strip()


def _load_files(state: CliState) -> None:
    json_path_text = input("Ruta del archivo JSON: ").strip().strip('"')
    proto_path_text = input("Ruta del archivo .proto: ").strip().strip('"')
    json_path = Path(json_path_text)
    proto_path = Path(proto_path_text)

    if not json_path.exists() or not json_path.is_file():
        print("ERROR: El archivo JSON no existe.")
        return
    if not proto_path.exists() or not proto_path.is_file():
        print("ERROR: El archivo .proto no existe.")
        return

    try:
        raw_content = json_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print("ERROR: El archivo JSON no tiene codificacion UTF-8 valida.")
        return
    except OSError as exc:
        print(f"ERROR: No se pudo leer el JSON: {exc}")
        return

    try:
        parsed_data = JsonParser().parse(raw_content, proto_path.name)
    except QaArtifactError as exc:
        print(f"ERROR: {exc}")
        logger.error("Error validando archivo: %s", exc)
        return

    state.parsed_data = parsed_data
    state.json_filename = json_path.name
    state.proto_filename = proto_path.name
    state.tester_names = []
    state.assignments = None
    state.artifacts = None
    logger.info("JSON cargado: %s (%d casos); proto: %s", json_path.name, len(parsed_data.test_cases), proto_path.name)
    print(f"OK: Archivo '{json_path.name}' validado correctamente.")


def _configure_testers(state: CliState) -> None:
    if state.parsed_data is None:
        print("Primero debes cargar JSON + .proto.")
        return

    total_cases = len(state.parsed_data.test_cases)
    if total_cases < MIN_TESTERS:
        print(f"ERROR: Hay {total_cases} caso(s); se necesitan al menos {MIN_TESTERS} para repartir.")
        return
    count_raw = input(f"Numero de testers [{MIN_TESTERS}-{total_cases}]: ").strip()
    try:
        count = int(count_raw)
    except ValueError:
        print("ERROR: Debes ingresar un numero entero.")
        return

    if count < MIN_TESTERS or count > total_cases:
        print("ERROR: Numero de testers fuera de rango.")
        return

    tester_names: List[str] = []
    for index in range(count):
        name = input(f"Nombre tester {index + 1} (max. {MAX_NAME_LENGTH} caracteres): ").strip()
        tester_names.append(name)

    try:
        resolved = resolve_names(tester_names)
    except InvalidTesterAssignmentError as exc:
        _print_safe(f"ERROR: {exc}")
        logger.warning("Testers rechazados (%s): %s", ", ".join(tester_names), exc)
        return
    for warning in resolved.warnings:
        _print_safe(f"AVISO: {warning}")
        logger.warning("Testers: %s", warning)

    state.tester_names = resolved.names
    state.assignments = None
    state.artifacts = None
    logger.info("Testers configurados (%d): %s", len(resolved.names), ", ".join(resolved.names))
    print("OK: Testers configurados.")


def _generate_artifacts(state: CliState) -> None:
    if state.parsed_data is None:
        print("Primero debes cargar JSON + .proto.")
        return
    if not state.tester_names:
        print("Primero debes configurar testers.")
        return

    try:
        assignments = TesterAssigner().assign(state.parsed_data.test_cases, state.tester_names)
        manager = ArtifactManager(output_dir=OUTPUT_DIR)
        artifacts = manager.generate(state.parsed_data, assignments)
    except InvalidTesterAssignmentError as exc:
        print(f"ERROR: {exc}")
        logger.error("Error de asignacion: %s", exc)
        return
    except OSError as exc:
        print(f"ERROR: No se pudieron guardar artefactos: {exc}")
        logger.error("Error de escritura: %s", exc)
        return

    state.assignments = assignments
    state.artifacts = artifacts
    _log_result(assignments, OUTPUT_DIR, "interactivo")
    print("OK: Artefactos generados.")
    print(f"Salida: {OUTPUT_DIR}")


def _show_summary(state: CliState) -> None:
    if state.parsed_data is None:
        print("No hay datos cargados.")
        return

    metadata = state.parsed_data.metadata
    print("\nResumen")
    print("-" * 72)
    print(f"SP objetivo     : {metadata.sp_objetivo}")
    print(f"Base de datos   : {metadata.base_datos}")
    print(f"Endpoint REST   : {metadata.endpoint}")
    print(f"Host gRPC       : {metadata.grpc_host}")
    print(f"Metodo gRPC     : {metadata.grpc_service_method}")
    print(f"Archivo .proto  : {metadata.proto_filename}")
    print(f"Total casos     : {len(state.parsed_data.test_cases)}")
    print(f"Total grupos    : {metadata.total_grupos}")

    if state.assignments:
        print("\nDistribucion por tester")
        for assignment in state.assignments:
            first_case = assignment.test_cases[0].id if assignment.test_cases else "-"
            last_case = assignment.test_cases[-1].id if assignment.test_cases else "-"
            print(
                f"- {assignment.tester_name}: {len(assignment.test_cases)} casos "
                f"(primero: {first_case}, ultimo: {last_case})"
            )
    else:
        print("\nAun no se genero la distribucion.")


def _run_batch_mode(json_path_text: str, proto_path_text: str, testers_csv: str, output_dir: Path = OUTPUT_DIR) -> int:
    logger.info("Modo parametros: json=%s proto=%s testers=%s salida=%s",
                json_path_text, proto_path_text, testers_csv, output_dir)
    state = CliState()
    json_path = Path(json_path_text)
    proto_path = Path(proto_path_text)

    if not json_path.exists() or not json_path.is_file():
        print("ERROR: El archivo JSON no existe.")
        return 1
    if not proto_path.exists() or not proto_path.is_file():
        print("ERROR: El archivo .proto no existe.")
        return 1

    try:
        raw_content = json_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print("ERROR: El archivo JSON no tiene codificacion UTF-8 valida.")
        return 1
    except OSError as exc:
        print(f"ERROR: No se pudo leer el JSON: {exc}")
        return 1

    try:
        state.parsed_data = JsonParser().parse(raw_content, proto_path.name)
    except QaArtifactError as exc:
        print(f"ERROR: {exc}")
        logger.error("Error validando archivo: %s", exc)
        return 1

    tester_names = [name.strip() for name in testers_csv.split(",") if name.strip()]
    if not tester_names:
        print("ERROR: Debes indicar testers en formato CSV, por ejemplo: Ana,Beto")
        return 1
    try:
        resolved = resolve_names(tester_names)
    except InvalidTesterAssignmentError as exc:
        _print_safe(f"ERROR: {exc}")
        logger.warning("Testers rechazados (%s): %s", testers_csv, exc)
        return 1
    for warning in resolved.warnings:
        _print_safe(f"AVISO: {warning}")
        logger.warning("Testers: %s", warning)
    state.tester_names = resolved.names

    try:
        assignments = TesterAssigner().assign(state.parsed_data.test_cases, state.tester_names)
        manager = ArtifactManager(output_dir=output_dir)
        artifacts = manager.generate(state.parsed_data, assignments)
    except InvalidTesterAssignmentError as exc:
        print(f"ERROR: {exc}")
        logger.error("Error de asignacion: %s", exc)
        return 1
    except OSError as exc:
        print(f"ERROR: No se pudieron guardar artefactos: {exc}")
        logger.error("Error de escritura: %s", exc)
        return 1

    state.assignments = assignments
    state.artifacts = artifacts
    _log_result(state.assignments, output_dir, "parametros")
    print("OK: Artefactos generados en modo no interactivo.")
    print(f"Salida: {output_dir}")
    _show_summary(state)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generador de Artefactos QA - CLI",
    )
    parser.add_argument("--json", dest="json_path", help="Ruta del archivo JSON de entrada")
    parser.add_argument("--proto", dest="proto_path", help="Ruta del archivo .proto")
    parser.add_argument(
        "--testers",
        dest="testers_csv",
        help="Lista de testers separada por comas. Ej: Ana,Beto,Carlos",
    )
    parser.add_argument(
        "--salida",
        dest="output_dir",
        help="Carpeta donde guardar los artefactos (por defecto: output/ del proyecto)",
    )
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    logger.info("Inicio CLI: %s", " ".join(sys.argv[1:]) or "modo interactivo")
    if args.json_path or args.proto_path or args.testers_csv:
        if not (args.json_path and args.proto_path and args.testers_csv):
            parser.error("Para modo no interactivo debes indicar --json, --proto y --testers.")
        output_dir = Path(args.output_dir) if args.output_dir else OUTPUT_DIR
        raise SystemExit(_run_batch_mode(args.json_path, args.proto_path, args.testers_csv, output_dir))

    _print_header()
    state = CliState()
    while True:
        _print_menu()
        option = _read_option()
        if option == "1":
            _load_files(state)
        elif option == "2":
            _configure_testers(state)
        elif option == "3":
            _generate_artifacts(state)
        elif option == "4":
            _show_summary(state)
        elif option == "5":
            print("Saliendo...")
            logger.info("Sesion interactiva finalizada por el usuario")
            return
        else:
            print("Opcion invalida. Intenta nuevamente.")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # error no controlado: queda en el log con su traza antes de salir
        logger.exception("Error no controlado en el CLI")
        raise
