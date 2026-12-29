"""One already paired iPhone over a rootless CoreDevice tunnel."""
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager

from pymobiledevice3.remote import tunnel_service
from pymobiledevice3.remote.core_device.pasteboard_service import PasteboardService
from pymobiledevice3.remote.remote_service_discovery import RemoteServiceDiscoveryService
from pymobiledevice3.remote.userspace_tunnel import UserspaceDialPlane, UserspaceRsdTunnel
from pymobiledevice3.services.mobile_image_mounter import auto_mount


@asynccontextmanager
async def wifi(serial):
    # UserspaceRsdTunnel normally tries USB first and needs usbmuxd even to
    # discover wireless devices. Select the paired Bonjour provider directly.
    async with AsyncExitStack() as stack:
        providers = await tunnel_service.get_remote_pairing_tunnel_services(udid=serial)
        if not providers:
            raise ConnectionError("phone not discovered")
        provider = providers[0]
        stack.push_async_callback(provider.close)
        for unused in providers[1:]:
            await unused.close()
        address = provider.writer.get_extra_info("sockname")[0]
        tunnel_service.USE_USERSPACE_TUNNEL = True
        link = await stack.enter_async_context(provider.start_tcp_tunnel())
        link.client.tun.set_peer(link.address)
        plane = await stack.enter_async_context(UserspaceDialPlane(link.client.tun, link.address))
        rsd = RemoteServiceDiscoveryService(
            (link.address, link.port), open_connection=plane.dial,
            auxiliary_metadata=link.auxiliary_metadata,
        )
        stack.push_async_callback(rsd.close)
        await rsd.connect()
        yield rsd, address


@asynccontextmanager
async def usb(serial):
    async with UserspaceRsdTunnel(serial=serial, autopair=False, remotepairing_fallback=False) as rsd:
        yield rsd, ""


async def connect(stack, serial, transport):
    async with asyncio.timeout(20):
        rsd, address = await stack.enter_async_context(transport(serial))
        if rsd.udid != serial:
            raise ConnectionError("unexpected device")
    if PasteboardService.SERVICE_NAME not in rsd.peer_info["Services"]:
        async with asyncio.timeout(120):
            await auto_mount(rsd)
        # The list of advertised services is fixed at handshake time.
        raise ConnectionError("refresh after developer image mount")
    return rsd, address
