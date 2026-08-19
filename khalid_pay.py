"""
khalid_pay.py — Paystack payment helpers.
If no API key is set, Paystack is simply unavailable and bank transfer is used.
"""
import aiohttp
import khalid_config as cfg


async def khalid_paystack_init(email, amount_kobo, reference):
    if not cfg.KHALID_PAYSTACK_SECRET:
        return None
    url = "https://api.paystack.co/transaction/initialize"
    headers = {
        "Authorization": f"Bearer {cfg.KHALID_PAYSTACK_SECRET}",
        "Content-Type": "application/json",
    }
    data = {"email": email, "amount": amount_kobo, "reference": reference}
    async with aiohttp.ClientSession() as s:
        async with s.post(url, headers=headers, json=data) as r:
            return await r.json()


async def khalid_paystack_verify(reference):
    if not cfg.KHALID_PAYSTACK_SECRET:
        return None
    url = f"https://api.paystack.co/transaction/verify/{reference}"
    headers = {"Authorization": f"Bearer {cfg.KHALID_PAYSTACK_SECRET}"}
    async with aiohttp.ClientSession() as s:
        async with s.get(url, headers=headers) as r:
            return await r.json()
