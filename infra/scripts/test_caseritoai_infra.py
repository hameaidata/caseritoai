"""[v2] Tests de infra/scripts/caseritoai_infra.py con AWS simulado (moto).

Correr: pip install pytest "moto[sts,dynamodb,cloudfront,ecr,s3,apigatewayv2]" openapi-spec-validator && python -m pytest -q infra/scripts
"""
import io, json, sys, zipfile, contextlib, importlib.util
import boto3, pytest
from moto import mock_aws

spec = importlib.util.spec_from_file_location("ci", str(__import__('pathlib').Path(__file__).with_name('caseritoai_infra.py')))
ci = importlib.util.module_from_spec(spec); sys.modules["ci"] = ci; spec.loader.exec_module(ci)

ENV = {"DEBUG": "false", "SECRET_KEY": "s" * 40,
       "DATABASE_URL": "postgresql+asyncpg://u:p@ep-x-pooler.us-east-1.aws.neon.tech/db?ssl=require",
       "REDIS_URL": "rediss://default:p@x.upstash.io:6379", "CRON_SECRET": "c" * 30,
       "OPENAI_API_KEY": "sk-abc", "CULQI_PUBLIC_KEY": "COPIA_AQUI_TU_CULQI_PUBLIC_KEY",
       "CULQI_SECRET_KEY": "COPIA_AQUI_TU_CULQI_SECRET_KEY", "ENABLE_INTERNAL_SCHEDULER": "false"}

def _zip():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z: z.writestr("h.py", "def h(e,c): return 1")
    return b.getvalue()

@pytest.fixture
def aws(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    with mock_aws():
        iam = boto3.client("iam")
        rol = iam.create_role(RoleName="r", AssumeRolePolicyDocument="{}")["Role"]["Arn"]
        lam = boto3.client("lambda")
        for fn, env in (("caseritoai-api", {"DATABASE_URL": "viejo", "WS_MANAGEMENT_ENDPOINT": "https://a.execute-api.us-east-1.amazonaws.com/production", "SECRET_KEY": "s"*40}),
                        ("caseritoai-ws", {})):
            lam.create_function(FunctionName=fn, Runtime="python3.12", Role=rol, Handler="h.h",
                                Code={"ZipFile": _zip()}, Environment={"Variables": env})
        f = tmp_path / "env.json"; f.write_text(json.dumps({"Variables": ENV}))
        yield lam, f

def env_de(lam, fn):
    return lam.get_function_configuration(FunctionName=fn)["Environment"]["Variables"]

def test_simulacion_no_escribe(aws):
    lam, f = aws
    assert ci.main(["--archivo", str(f), "sincronizar"]) == 0
    assert env_de(lam, "caseritoai-api")["DATABASE_URL"] == "viejo"

def test_aplicar_merge_y_subconjunto_ws(aws):
    lam, f = aws
    assert ci.main(["--archivo", str(f), "sincronizar", "--aplicar"]) == 0
    api, ws = env_de(lam, "caseritoai-api"), env_de(lam, "caseritoai-ws")
    assert api["DATABASE_URL"] == ENV["DATABASE_URL"]
    assert "WS_MANAGEMENT_ENDPOINT" in api                      # conservada (merge)
    assert "CULQI_SECRET_KEY" not in api                        # placeholder NO se sube
    assert set(ws) == {"SECRET_KEY", "REDIS_URL"}               # ws solo lo que necesita
    assert ws["SECRET_KEY"] == api["SECRET_KEY"]

def test_bloquea_rotacion_secret_key(aws):
    lam, f = aws
    d = json.loads(f.read_text()); d["Variables"]["SECRET_KEY"] = "n" * 40; f.write_text(json.dumps(d))
    assert ci.main(["--archivo", str(f), "sincronizar", "--aplicar"]) == 1
    assert env_de(lam, "caseritoai-api")["SECRET_KEY"] == "s" * 40
    assert ci.main(["--archivo", str(f), "sincronizar", "--aplicar", "--rotar-secret-key"]) == 0
    assert env_de(lam, "caseritoai-api")["SECRET_KEY"] == "n" * 40

def test_formato_invalido_no_sincroniza(aws):
    lam, f = aws
    d = json.loads(f.read_text()); d["Variables"]["SECRET_KEY"] = "corta"; f.write_text(json.dumps(d))
    assert ci.main(["--archivo", str(f), "sincronizar", "--aplicar"]) == 1
    assert env_de(lam, "caseritoai-api")["DATABASE_URL"] == "viejo"

def test_salida_nunca_muestra_secretos(aws, capsys):
    lam, f = aws
    ci.main(["--archivo", str(f), "sincronizar", "--github"])
    ci.main(["--archivo", str(f), "verificar", "--solo-formato"])
    out = capsys.readouterr().out
    for v in ("s" * 40, "c" * 30, "sk-abc", "ep-x-pooler", "x.upstash.io"):
        assert v not in out

def test_conectividad_falla_rapido_sin_red(aws, capsys):
    import time
    lam, f = aws
    t = time.time()
    ci.main(["--archivo", str(f), "verificar"])
    assert time.time() - t < 60
    out = capsys.readouterr().out
    assert "Neon PostgreSQL" in out and "Upstash Redis" in out


# ── inventario ──────────────────────────────────────────────────────────────

def _dist(cf, alias, ref):
    return cf.create_distribution(DistributionConfig={
        "CallerReference": ref, "Comment": ref, "Enabled": True,
        "Aliases": {"Quantity": 1, "Items": [alias]},
        "Origins": {"Quantity": 1, "Items": [{"Id": "o", "DomainName": "x.lambda-url.us-east-1.on.aws",
                    "CustomOriginConfig": {"HTTPPort": 80, "HTTPSPort": 443, "OriginProtocolPolicy": "https-only"}}]},
        "DefaultCacheBehavior": {"TargetOriginId": "o", "ViewerProtocolPolicy": "redirect-to-https",
                                 "ForwardedValues": {"QueryString": True, "Cookies": {"Forward": "none"}},
                                 "MinTTL": 0, "TrustedSigners": {"Enabled": False, "Quantity": 0}},
    })["Distribution"]["Id"]


def test_inventario_distingue_recursos_propios_y_ajenos(aws, capsys):
    lam, f = aws
    boto3.client("ecr").create_repository(repositoryName="caseritoai-api")
    boto3.client("dynamodb").create_table(TableName="caseritoai-ws-connections",
        KeySchema=[{"AttributeName": "connection_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "connection_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    cf = boto3.client("cloudfront")
    propia = _dist(cf, "caseritoai.hameraidata.com", "api")
    landing = _dist(cf, "www.hameraidata.com", "landing")
    assert ci.main(["inventario"]) == 0
    out = capsys.readouterr().out
    assert "Lambda caseritoai-api" in out and "Function URL" in out
    assert f"Id {propia}" in out
    assert landing in out and "NO borrar" in out
    assert "DynamoDB caseritoai-ws-connections" in out
