"""S12: nối dataset Gold với lần huấn luyện MLflow (Track 5 / Module 6).

MLflow 3 chưa phát OpenLineage, nên lab nối hai phía bằng tay: tag trên run MLflow mang digest
snapshot Gold, và sự kiện OpenLineage của job huấn luyện mang facet "mlflow" trỏ về run đó.
"""

import json

from lib.clock import parse_utc, run_id, utc
from lib.runevent import RUN_SCHEMA, dataset_version_facet
from stretch.ol_facets import MLFLOW_SCHEMA, NAMESPACE, PRODUCER

TRAIN_JOB = "train_cancel_model"


def _require_allowed(record: dict) -> None:
    if not isinstance(record, dict) or record.get("allowed") is not True:
        raise ValueError("Cổng chưa PUBLISH nên không được huấn luyện")


def training_run_record(gate: dict, snapshot: dict, params: dict) -> dict:
    """Nhận kết quả cổng {"decision": "PUBLISH" | "HOLD", "reason", "candidate_id"},
    snapshot Gold {"name", "version", "sha256", "rows"} và tham số huấn luyện.
    Cổng không PUBLISH: trả {"allowed": False, "reason": "GATE_" + decision, "tags": {}}.
    Ngược lại trả:
    {"allowed": True, "reason": None,
     "tags": {"lineage.dataset_name", "lineage.dataset_version", "lineage.dataset_sha256",
              "lineage.gate_decision", "lineage.candidate_id"},
     "dataset": {"name", "digest": 16 ký tự đầu của sha256, "context": "training", "rows"},
     "params": params}
    Giá trị tag là chuỗi (MLflow lưu tag dạng chuỗi).
    """
    decision = gate.get("decision")
    if decision != "PUBLISH":
        return {"allowed": False, "reason": f"GATE_{decision}", "tags": {}}
    tags = {
        "lineage.dataset_name": snapshot["name"],
        "lineage.dataset_version": snapshot["version"],
        "lineage.dataset_sha256": snapshot["sha256"],
        "lineage.gate_decision": decision,
        "lineage.candidate_id": gate.get("candidate_id"),
    }
    return {"allowed": True, "reason": None,
            "tags": {key: str(value) for key, value in tags.items()},  # tag MLflow luôn là chuỗi
            "dataset": {"name": snapshot["name"], "digest": snapshot["sha256"][:16],
                        "context": "training", "rows": snapshot["rows"]},
            "params": params}


def training_event(record: dict, mlflow_run_id: str, experiment: str, event_time: str) -> dict:
    """Nhận record cho phép huấn luyện, run_id MLflow, tên experiment và eventTime UTC.
    Trả RunEvent COMPLETE cho job TRAIN_JOB:
    - runId = run_id(dataset_version, TRAIN_JOB) từ lib.clock.
    - input là dataset Gold (namespace NAMESPACE) với facet version = dataset_version
      (dùng lib.runevent.dataset_version_facet).
    - run.facets.mlflow = {"_producer": PRODUCER, "_schemaURL": MLFLOW_SCHEMA,
      "runId": mlflow_run_id, "experiment": experiment, "datasetDigest": digest}.
    - outputs rỗng. validate_full phải qua.
    record không cho phép thì ném ValueError.
    """
    _require_allowed(record)
    version = record["tags"]["lineage.dataset_version"]
    digest = record["dataset"]["digest"]
    return {
        "eventType": "COMPLETE", "eventTime": utc(parse_utc(event_time)), "producer": PRODUCER,
        "schemaURL": RUN_SCHEMA + "#/$defs/RunEvent",
        "run": {"runId": run_id(version, TRAIN_JOB), "facets": {"mlflow": {
            "_producer": PRODUCER, "_schemaURL": MLFLOW_SCHEMA,
            "runId": mlflow_run_id, "experiment": experiment, "datasetDigest": digest}}},
        "job": {"namespace": NAMESPACE, "name": TRAIN_JOB, "facets": {}},
        "inputs": [{"namespace": NAMESPACE, "name": record["dataset"]["name"],
                    "facets": {"version": dataset_version_facet(version)}}],
        "outputs": [],
    }


def log_to_mlflow(record: dict, tracking_uri: str, experiment: str) -> str:
    """Tùy chọn, cần extra obs (mlflow-skinny + sqlalchemy/alembic cho backend sqlite).
    Từ chối (ValueError) nếu record không allowed. Ghi một run MLflow:
    log_params(record["params"]), set_tags(record["tags"]) và một dataset input dùng
    mlflow.entities.Dataset(name, digest, source_type, source) + DatasetInput với InputTag
    "mlflow.data.context" = record["dataset"]["context"], gửi qua MlflowClient.log_inputs.
    (mlflow.data.MetaDataset cần mlflow.types/numpy nên không chạy với bản skinny.)
    Trả run_id. Không gọi mạng ngoài: tracking_uri là sqlite cục bộ trong bài kiểm.
    """
    _require_allowed(record)
    from mlflow import MlflowClient
    from mlflow.entities import Dataset, DatasetInput, InputTag, Param

    client = MlflowClient(tracking_uri=tracking_uri)
    found = client.get_experiment_by_name(experiment)
    experiment_id = found.experiment_id if found else client.create_experiment(experiment)
    run = client.create_run(experiment_id, tags=record["tags"])
    identifier = run.info.run_id
    try:
        client.log_batch(identifier, params=[Param(str(k), str(v)) for k, v in record["params"].items()])
        info = record["dataset"]
        source = json.dumps({"uri": f"{NAMESPACE}/{info['name']}",
                             "version": record["tags"]["lineage.dataset_version"]})
        dataset = Dataset(name=info["name"], digest=info["digest"], source_type="gold_snapshot", source=source)
        client.log_inputs(identifier, [DatasetInput(dataset, tags=[InputTag("mlflow.data.context",
                                                                             info["context"])])])
        client.set_terminated(identifier, "FINISHED")
    except Exception:
        client.set_terminated(identifier, "FAILED")
        raise
    return identifier
