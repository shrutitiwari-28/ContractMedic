from backend.app.services.contract_intelligence_service import run_contract_intelligence
from backend.app.services.field_comparator_service import compare_matched_fields
from backend.app.services.param_checker_service import check_matched_params
from backend.app.services.route_matcher_service import match_routes
from backend.app.services.unified_contract_service import ContractField, UnifiedEndpointContract


def test_route_matching_and_method_mismatch():
    contracts = [
        UnifiedEndpointContract(
            side="backend",
            source="fastapi",
            method="GET",
            raw_path="/api/products/{product_id}",
            normalized_path="/api/products/{param}",
            file_path="app/routes/products.py",
            line_number=12,
        ),
        UnifiedEndpointContract(
            side="backend",
            source="fastapi",
            method="POST",
            raw_path="/api/orders",
            normalized_path="/api/orders",
            file_path="app/routes/orders.py",
            line_number=20,
        ),
        UnifiedEndpointContract(
            side="frontend",
            source="axios",
            method="GET",
            raw_path="/api/products/101?include=meta",
            normalized_path="/api/products/{param}",
            file_path="src/api.ts",
            line_number=18,
        ),
        UnifiedEndpointContract(
            side="frontend",
            source="axios",
            method="GET",
            raw_path="/api/orders",
            normalized_path="/api/orders.ts",
            file_path="src/orders.ts",
            line_number=9,
        ),
    ]
    contracts[3].normalized_path = "/api/orders"

    out = match_routes(contracts)
    assert len(out["matched_pairs"]) == 1
    issues = {i.issue: i.to_dict() for i in out["route_issues"]}
    assert "METHOD_MISMATCH" in issues
    assert issues["METHOD_MISMATCH"]["endpoint"] == "/api/orders"
    assert issues["METHOD_MISMATCH"]["evidence"]["backend_methods"] == ["POST"]


def test_query_param_mismatch():
    be = UnifiedEndpointContract(
        side="backend",
        source="fastapi",
        method="GET",
        raw_path="/api/products/{product_id}",
        normalized_path="/api/products/{param}",
        file_path="app/routes/products.py",
        line_number=12,
        query_params=["currency"],
    )
    fe = UnifiedEndpointContract(
        side="frontend",
        source="axios",
        method="GET",
        raw_path="/api/products/101?include=meta",
        normalized_path="/api/products/{param}",
        file_path="src/api.ts",
        line_number=18,
    )

    diffs = [d.to_dict() for d in check_matched_params([(be, fe)])]
    assert len(diffs) == 1
    assert diffs[0]["issue"] == "PARAM_MISMATCH"
    assert diffs[0]["evidence"]["missing_in_backend"] == ["include"]
    assert diffs[0]["evidence"]["missing_in_frontend"] == ["currency"]


def test_field_type_and_extra_field_mismatch():
    be = UnifiedEndpointContract(
        side="backend",
        source="fastapi",
        method="GET",
        raw_path="/api/products/{product_id}",
        normalized_path="/api/products/{param}",
        file_path="app/routes/products.py",
        line_number=12,
        fields=[
            ContractField(name="product_id", normalized_type="number", raw_type="int", required=True),
            ContractField(name="price", normalized_type="string", raw_type="str", required=True),
            ContractField(name="stock_qty", normalized_type="number", raw_type="int", required=True),
        ],
    )
    fe = UnifiedEndpointContract(
        side="frontend",
        source="axios",
        method="GET",
        raw_path="/api/products/101",
        normalized_path="/api/products/{param}",
        file_path="src/api.ts",
        line_number=18,
        fields=[
            ContractField(name="product_id", normalized_type="number", raw_type="number", required=True),
            ContractField(name="price", normalized_type="number", raw_type="number", required=True),
        ],
    )

    diffs = [d.to_dict() for d in compare_matched_fields([(be, fe)])]
    type_diffs = [d for d in diffs if d["issue"] == "TYPE_MISMATCH"]
    extra_diffs = [d for d in diffs if d["issue"] == "EXTRA_FIELD"]

    assert len(type_diffs) == 1
    assert type_diffs[0]["field"] == "price"
    assert type_diffs[0]["backend_type"] == "string"
    assert type_diffs[0]["frontend_type"] == "number"
    assert type_diffs[0]["confidence"] == 1.0
    assert len(extra_diffs) == 1
    assert extra_diffs[0]["field"] == "stock_qty"


def test_full_phase3_intelligence_report():
    contracts = [
        UnifiedEndpointContract(
            side="backend",
            source="fastapi",
            method="GET",
            raw_path="/api/products/{product_id}",
            normalized_path="/api/products/{param}",
            file_path="app/routes/products.py",
            line_number=12,
            query_params=["currency"],
            fields=[
                ContractField(name="product_id", normalized_type="number", raw_type="int", required=True),
                ContractField(name="price", normalized_type="string", raw_type="str", required=True),
            ],
        ),
        UnifiedEndpointContract(
            side="frontend",
            source="axios",
            method="GET",
            raw_path="/api/products/101?include=meta",
            normalized_path="/api/products/{param}",
            file_path="src/api.ts",
            line_number=18,
            fields=[
                ContractField(name="product_id", normalized_type="number", raw_type="number", required=True),
                ContractField(name="price", normalized_type="number", raw_type="number", required=True),
            ],
        ),
    ]

    report = run_contract_intelligence(contracts)
    assert report["summary"]["total_mismatches"] == 2
    assert report["summary"]["by_issue"] == {"PARAM_MISMATCH": 1, "TYPE_MISMATCH": 1}
    assert report["findings"][0]["severity"] == "HIGH"