import unittest
from unittest.mock import Mock, patch

from music_discovery.page_retriever import (
    PageRetrievalError,
    fetch_page,
)


PUBLIC_DNS = [(2, 1, 6, "", ("93.184.216.34", 0))]


class PageRetrieverTests(unittest.TestCase):

    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_extracts_title_and_readable_text(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS

        pool = Mock()
        response = Mock()
        response.status = 200
        response.headers = {"Content-Type": "text/html"}
        response.read.side_effect = [
            b"<html><head><title>Test Article</title></head>"
            b"<body><nav>Menu</nav><main><h1>Hello</h1>"
            b"<p>Useful article text.</p></main>"
            b"<script>Ignore this</script></body></html>",
            b"",
        ]
        mock_request.return_value = (pool, response)

        result = fetch_page("https://example.com/article")

        self.assertEqual(result["title"], "Test Article")
        self.assertIn("Useful article text.", result["text"])
        self.assertNotIn("Ignore this", result["text"])
        self.assertNotIn("Menu", result["text"])
        pool.close.assert_called_once()

    def test_rejects_non_http_url(self):
        with self.assertRaises(PageRetrievalError):
            fetch_page("file:///etc/passwd")

    def test_rejects_localhost(self):
        with self.assertRaises(PageRetrievalError):
            fetch_page("http://localhost")

    def test_rejects_private_ip(self):
        with self.assertRaises(PageRetrievalError):
            fetch_page("http://127.0.0.1")

    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_private_dns_destination(self, mock_dns):
        mock_dns.return_value = [
            (2, 1, 6, "", ("192.168.1.10", 0))
        ]

        with self.assertRaises(PageRetrievalError):
            fetch_page("https://example.com")

    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_oversized_page(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS

        pool = Mock()
        response = Mock()
        response.status = 200
        response.headers = {
            "Content-Type": "text/html",
            "Content-Length": str(3 * 1024 * 1024),
        }
        mock_request.return_value = (pool, response)

        with self.assertRaises(PageRetrievalError):
            fetch_page("https://example.com")

        pool.close.assert_called_once()

    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_unexpected_http_status(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS

        pool = Mock()
        response = Mock()
        response.status = 304
        response.headers = {"Content-Type": "text/html"}
        mock_request.return_value = (pool, response)

        with self.assertRaisesRegex(PageRetrievalError, "HTTP 304"):
            fetch_page("https://example.com")

        pool.close.assert_called_once()

    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_non_html_content(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS

        pool = Mock()
        response = Mock()
        response.status = 200
        response.headers = {"Content-Type": "application/pdf"}
        mock_request.return_value = (pool, response)

        with self.assertRaises(PageRetrievalError):
            fetch_page("https://example.com/file.pdf")

        pool.close.assert_called_once()

    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_redirect_to_private_ip(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS

        pool = Mock()
        response = Mock()
        response.status = 302
        response.headers = {"Location": "http://127.0.0.1/"}
        mock_request.return_value = (pool, response)

        with self.assertRaises(PageRetrievalError):
            fetch_page("https://example.com")

        pool.close.assert_called_once()
        mock_request.assert_called_once()

    def test_rejects_nonstandard_port(self):
        with self.assertRaises(PageRetrievalError):
            fetch_page("https://example.com:8080")

    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_follows_successful_redirect(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS

        redirect_pool = Mock()
        redirect_response = Mock()
        redirect_response.status = 301
        redirect_response.headers = {
            "Location": "https://example.com/final"
        }

        final_pool = Mock()
        final_response = Mock()
        final_response.status = 200
        final_response.headers = {"Content-Type": "text/html"}
        final_response.read.side_effect = [
            b"<html><head><title>Final Page</title></head>"
            b"<body><p>Redirect worked.</p></body></html>",
            b"",
        ]

        mock_request.side_effect = [
            (redirect_pool, redirect_response),
            (final_pool, final_response),
        ]

        result = fetch_page("https://example.com/start")

        self.assertEqual(result["url"], "https://example.com/final")
        self.assertEqual(result["title"], "Final Page")
        self.assertIn("Redirect worked.", result["text"])
        self.assertEqual(mock_request.call_count, 2)
        redirect_pool.close.assert_called_once()
        final_pool.close.assert_called_once()


    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_too_many_redirects(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS
        pools = []

        def redirect_forever(parsed, ip):
            pool = Mock()
            response = Mock()
            response.status = 302
            response.headers = {"Location": "/another-page"}
            pools.append(pool)
            return pool, response

        mock_request.side_effect = redirect_forever

        with self.assertRaisesRegex(PageRetrievalError, "Too many redirects"):
            fetch_page("https://example.com/start")

        self.assertEqual(mock_request.call_count, 6)
        for pool in pools:
            pool.close.assert_called_once()


    @patch("music_discovery.page_retriever._request")
    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_streaming_page_over_size_limit(self, mock_dns, mock_request):
        mock_dns.return_value = PUBLIC_DNS

        pool = Mock()
        response = Mock()
        response.status = 200
        response.headers = {"Content-Type": "text/html"}
        response.read.side_effect = [b"x" * (2 * 1024 * 1024 + 1)]
        mock_request.return_value = (pool, response)

        with self.assertRaisesRegex(PageRetrievalError, "2 MB limit"):
            fetch_page("https://example.com")

        pool.close.assert_called_once()
        response.close.assert_called_once()


    @patch("music_discovery.page_retriever.socket.getaddrinfo")
    def test_rejects_mixed_public_and_private_dns_results(self, mock_dns):
        mock_dns.return_value = [
            (2, 1, 6, "", ("93.184.216.34", 0)),
            (2, 1, 6, "", ("192.168.1.10", 0)),
        ]

        with self.assertRaises(PageRetrievalError):
            fetch_page("https://example.com")


if __name__ == "__main__":
    unittest.main()
