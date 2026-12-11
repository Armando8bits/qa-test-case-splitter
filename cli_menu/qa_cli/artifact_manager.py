import json
from dataclasses import dataclass
from pathlib import Path
from typing import List

from .detailed_txt_builder import DetailedTxtBuilder
from .grpcurl_builder import GrpcurlCommandBuilder
from .models import ParsedData, TesterAssignment
from .postman_builder import PostmanCollectionBuilder
from .txt_builder import TxtReportBuilder


@dataclass(frozen=True)
class GeneratedArtifacts:
    postman_collection: bytes
    txt_distribution: bytes
    grpcurl_commands: bytes
    detailed_txt_cases: bytes


class ArtifactManager:
    POSTMAN_FILENAME = "postman_collection.json"
    TXT_ZIP_FILENAME = "distribucion_ejecucion_por_tester.zip"
    GRPCURL_ZIP_FILENAME = "comandos_grpcurl_por_tester.zip"
    DETAILED_TXT_ZIP_FILENAME = "casos_detallados_por_tester.zip"

    def __init__(self, output_dir: Path) -> None:
        self._output_dir = output_dir
        self._postman_builder = PostmanCollectionBuilder()
        self._txt_builder = TxtReportBuilder()
        self._grpcurl_builder = GrpcurlCommandBuilder()
        self._detailed_txt_builder = DetailedTxtBuilder()

    def generate(self, parsed_data: ParsedData, assignments: List[TesterAssignment]) -> GeneratedArtifacts:
        postman_collection = self._postman_builder.build(parsed_data.metadata, assignments)
        txt_zip_bytes = self._txt_builder.build(assignments)
        grpcurl_zip_bytes = self._grpcurl_builder.build(parsed_data.metadata, assignments)
        detailed_txt_zip_bytes = self._detailed_txt_builder.build(parsed_data.metadata, assignments)
        postman_bytes = json.dumps(postman_collection, ensure_ascii=False, indent=2).encode("utf-8")

        self._persist(self.POSTMAN_FILENAME, postman_bytes)
        self._persist(self.TXT_ZIP_FILENAME, txt_zip_bytes)
        self._persist(self.GRPCURL_ZIP_FILENAME, grpcurl_zip_bytes)
        self._persist(self.DETAILED_TXT_ZIP_FILENAME, detailed_txt_zip_bytes)
        return GeneratedArtifacts(
            postman_collection=postman_bytes,
            txt_distribution=txt_zip_bytes,
            grpcurl_commands=grpcurl_zip_bytes,
            detailed_txt_cases=detailed_txt_zip_bytes,
        )

    def _persist(self, filename: str, content: bytes) -> None:
        self._output_dir.mkdir(parents=True, exist_ok=True)
        path = self._output_dir / filename
        path.write_bytes(content)
