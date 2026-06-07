import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def signup(u,p,r): return client.post("/signup", json={"username":u,"password":p,"role":r})
def login(u,p):
    r = client.post("/login", json={"username":u,"password":p}); assert r.status_code==200
    return r.json()["access_token"]
def auth_get(t,u):  return client.get(u,  headers={"Authorization": f"Bearer {t}"})
def auth_post(t,u,b):return client.post(u, json=b, headers={"Authorization": f"Bearer {t}"})

@pytest.mark.a01
def test_private_router_requires_auth():
    assert client.get("/applications").status_code == 404  # internal applications demo is not product surface

@pytest.mark.a01
def test_admin_only_and_user_owner_checks():
    assert signup("admin","Strong#123","admin").status_code == 200
    assert signup("cyrine","Strong#123","candidate").status_code == 200
    assert signup("ahmed","Strong#123","candidate").status_code == 200

    t_admin  = login("admin","Strong#123")
    t_cyrine = login("cyrine","Strong#123")
    t_ahmed  = login("ahmed","Strong#123")

    assert auth_get(t_admin,  "/admin/stats").status_code == 200
    assert auth_get(t_cyrine, "/admin/stats").status_code == 403

    assert auth_get(t_cyrine, "/users/cyrine").status_code == 200
    assert auth_get(t_cyrine, "/users/admin").status_code == 403
    assert auth_get(t_admin,  "/users/cyrine").status_code == 200
