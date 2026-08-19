"""
khalid_ptero.py — talks to the Pterodactyl panel Application API.
Creates a panel user for the buyer, then spins up their server.
"""
import aiohttp
import logging
from khalid_config import (
    KHALID_PTERO_URL, KHALID_PTERO_KEY, KHALID_PTERO_EGG,
    KHALID_PTERO_NODE, KHALID_PTERO_LOC, KHALID_PTERO_MEM,
    KHALID_PTERO_DISK, KHALID_PTERO_CPU,
)

khalid_log_warning = logging.getLogger("khalid_ptero").warning

KHALID_HEADERS = {
    "Authorization": f"Bearer {KHALID_PTERO_KEY}",
    "Accept": "application/json",
    "Content-Type": "application/json",
}


async def khalid_ptero_request(method, path, data=None):
    url = f"{KHALID_PTERO_URL}/api/application/{path}"
    async with aiohttp.ClientSession() as s:
        async with s.request(method, url, headers=KHALID_HEADERS, json=data) as r:
            if r.status == 204:
                return {}
            body = await r.json()
            if r.status >= 400:
                raise Exception(f"Pterodactyl {r.status}: {body}")
            return body


async def khalid_find_user(email):
    res = await khalid_ptero_request("GET", f"users?filter[email]={email}")
    for u in res.get("data", []):
        if u["attributes"]["email"].lower() == email.lower():
            return u["attributes"]
    return None


async def khalid_create_user(email, username, first_name, password=None):
    payload = {
        "email": email,
        "username": username,
        "first_name": first_name,
        "last_name": "KhalidHost",
        "password": password or __import__("secrets").token_urlsafe(16),
        "root_admin": False,
    }
    res = await khalid_ptero_request("POST", "users", payload)
    return res["attributes"]


async def khalid_create_server(user_id, plan):
    egg_id = plan.get("egg_id", KHALID_PTERO_EGG)
    # fetch the egg (nested under its nest) to learn environment variables
    env = {"SERVER_MEMORY": str(plan.get("memory", KHALID_PTERO_MEM))}
    try:
        egg_res = await khalid_ptero_request("GET", f"nests/1/eggs/{egg_id}?include=variables")
        for v in egg_res["attributes"].get("relationships", {}).get("variables", {}).get("data", []):
            attr = v["attributes"]
            key = attr["env_variable"]
            if key in env:
                continue
            dflt = attr.get("default_value")
            if dflt not in (None, ""):
                env[key] = dflt
            elif attr.get("required"):
                env[key] = "latest" if "VERSION" in key else "server.jar"
    except Exception as e:
        khalid_log_warning(f"egg fetch failed: {e}")
    name = f"khalid-{plan['id']}-{user_id}"
    payload = {
        "name": name,
        "user": user_id,
        "egg": egg_id,
        "docker_image": plan.get("docker_image", "ghcr.io/pterodactyl/yolks:java_17"),
        "startup": plan.get("startup", "java -Xms128M -Xmx{{SERVER_MEMORY}}M -jar server.jar"),
        "environment": env,
        "limits": {
            "memory": plan.get("memory", KHALID_PTERO_MEM),
            "disk": plan.get("disk", KHALID_PTERO_DISK),
            "cpu": plan.get("cpu", KHALID_PTERO_CPU),
            "swap": 0,
            "io": 500,
        },
        "feature_limits": {"databases": 1, "backups": 1},
        "allocation": {"default": 0},
        "deploy": {
            "locations": [KHALID_PTERO_LOC],
            "dedicated_ip": False,
            "port_range": [],
        },
        "start_on_completion": True,
    }
    res = await khalid_ptero_request("POST", "servers", payload)
    return res["attributes"]


async def khalid_delete_server(server_id):
    return await khalid_ptero_request("DELETE", f"servers/{server_id}")


async def khalid_suspend_server(server_id):
    return await khalid_ptero_request("POST", f"servers/{server_id}/suspend")


async def khalid_unsuspend_server(server_id):
    return await khalid_ptero_request("POST", f"servers/{server_id}/unsuspend")


def khalid_gen_password():
    return __import__("secrets").token_urlsafe(12)
