import ipaddress
import socket
import ssl
from urllib.parse import urljoin, urlparse

from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.util import Timeout


TIMEOUT = 15
MAX_PAGE_SIZE = 2 * 1024 * 1024
MAX_REDIRECTS = 5
USER_AGENT = "PersonalMusicServer/1.0"


class PageRetrievalError(Exception):
    """Raised when a web page cannot be safely retrieved."""


def _validate_url(url):
    try:
        parsed = urlparse(url)

        if parsed.scheme not in ("http", "https"):
            raise PageRetrievalError("Only HTTP and HTTPS URLs are allowed.")

        if not parsed.hostname or parsed.username or parsed.password:
            raise PageRetrievalError("Invalid URL.")

        hostname = parsed.hostname.lower()
        default_port = 443 if parsed.scheme == "https" else 80

        if parsed.port not in (None, default_port):
            raise PageRetrievalError("Non-standard ports are not allowed.")

        if hostname == "localhost" or hostname.endswith(".localhost"):
            raise PageRetrievalError("Local addresses are not allowed.")

        # Check literal IP addresses directly; never resolve them through DNS.
        try:
            literal_ip = ipaddress.ip_address(hostname)
            addresses = [literal_ip]
        except ValueError:
            dns_results = socket.getaddrinfo(
                hostname,
                default_port,
                type=socket.SOCK_STREAM,
            )
            addresses = [
                ipaddress.ip_address(result[4][0])
                for result in dns_results
            ]

        if not addresses:
            raise PageRetrievalError("Hostname could not be resolved.")

        # Reject the hostname if any resolved address is not public.
        for ip in addresses:
            if not ip.is_global:
                raise PageRetrievalError(
                    "Private or non-public network addresses are blocked."
                )

        return parsed, addresses[0]

    except PageRetrievalError:
        raise
    except (ValueError, OSError) as exc:
        raise PageRetrievalError("Invalid or unreachable URL.") from exc


def _request(parsed, ip):
    hostname = parsed.hostname
    port = 443 if parsed.scheme == "https" else 80

    if ":" in hostname:
        host_header = f"[{hostname}]"
    else:
        host_header = hostname

    headers = {
        "Host": host_header,
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }

    if parsed.scheme == "https":
        pool = HTTPSConnectionPool(
            host=str(ip),
            port=port,
            timeout=Timeout(total=TIMEOUT),
            maxsize=1,
            block=True,
            ssl_context=ssl.create_default_context(),
            server_hostname=hostname,
            assert_hostname=hostname,
        )
    else:
        pool = HTTPConnectionPool(
            host=str(ip),
            port=port,
            timeout=Timeout(total=TIMEOUT),
            maxsize=1,
            block=True,
        )

    path = parsed.path or "/"

    if parsed.query:
        path += "?" + parsed.query

    try:
        response = pool.urlopen(
            "GET",
            path,
            headers=headers,
            redirect=False,
            retries=False,
            preload_content=False,
        )
        return pool, response

    except Exception:
        pool.close()
        raise


def fetch_page(url):
    current_url = url

    for redirect_count in range(MAX_REDIRECTS + 1):
        parsed, ip = _validate_url(current_url)

        try:
            pool, response = _request(parsed, ip)
        except Exception as exc:
            raise PageRetrievalError("Page request failed.") from exc

        try:
            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")

                if not location:
                    raise PageRetrievalError("Redirect has no destination.")

                if redirect_count == MAX_REDIRECTS:
                    raise PageRetrievalError("Too many redirects.")

                current_url = urljoin(current_url, location)
                continue

            if response.status != 200:
                raise PageRetrievalError(
                    f"Website returned HTTP {response.status}."
                )

            content_type = response.headers.get(
                "Content-Type", ""
            ).split(";")[0].strip().lower()

            if content_type not in (
                "text/html",
                "application/xhtml+xml",
            ):
                raise PageRetrievalError("The URL does not contain an HTML page.")

            content_length = response.headers.get("Content-Length")

            if content_length:
                try:
                    if int(content_length) > MAX_PAGE_SIZE:
                        raise PageRetrievalError("Page exceeds the 2 MB limit.")
                except ValueError as exc:
                    raise PageRetrievalError(
                        "Invalid page size header."
                    ) from exc

            chunks = []
            total_size = 0

            while True:
                chunk = response.read(8192)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_PAGE_SIZE:
                    raise PageRetrievalError("Page exceeds the 2 MB limit.")

                chunks.append(chunk)

        finally:
            response.close()
            pool.close()

        from lxml import html

        try:
            document = html.fromstring(b"".join(chunks))

            titles = document.xpath("//title")
            title = (
                " ".join(titles[0].itertext()).strip()
                if titles else ""
            )

            for element in document.xpath(
                "//script | //style | //nav | //footer | //header "
                "| //aside | //form | //noscript | //svg"
            ):
                element.drop_tree()

            text = " ".join(
                part.strip()
                for part in document.xpath("//body//text()")
                if part.strip()
            )

        except (ValueError, TypeError) as exc:
            raise PageRetrievalError("Could not parse the HTML page.") from exc

        return {
            "url": current_url,
            "title": title,
            "text": text,
            "content_type": content_type,
            "size_bytes": total_size,
        }

    raise PageRetrievalError("Too many redirects.")
