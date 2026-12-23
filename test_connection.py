import unittest
from unittest.mock import Mock, MagicMock
from urllib.error import HTTPError, URLError
import socket
import ssl
import json
from discord_link import DiscordLink, APIError, ConnectionIssue, HTTP_USER_AGENT, safe_connection_message

class ServerLoadingTests(unittest.TestCase):
    def setUp(self):
        self.link=DiscordLink("local-fake-test-token")
        self.link._opener=Mock()

    def respond(self, body):
        response=MagicMock()
        response.__enter__.return_value.read.return_value=body
        self.link._opener.open.return_value=response

    def test_original_read_only_request(self):
        self.respond(json.dumps([{"id":"2","name":"Z"},{"id":"1","name":"A"}]).encode())
        result=self.link.guilds()
        self.assertEqual([x["id"] for x in result],["1","2"])
        req=self.link._opener.open.call_args.args[0]
        self.assertEqual(req.get_method(),"GET")
        self.assertEqual(req.full_url,"https://discord.com/api/v10/users/@me/guilds")
        self.assertIsNone(req.data)
        self.assertEqual(req.get_header("User-agent"), HTTP_USER_AGENT)
        self.assertEqual(req.get_header("Authorization"),"local-fake-test-token")

    def test_token_not_printed_when_unexpected_error(self):
        self.assertNotIn("secret-placeholder",safe_connection_message(ValueError("secret-placeholder")))

    def test_non_json_response_reported_without_body(self):
        self.respond(b"<html>private server content</html>")
        with self.assertRaisesRegex(ConnectionIssue,"non-JSON") as caught:
            self.link.guilds()
        self.assertNotIn("private server content",str(caught.exception))

    def test_wrong_shape_reported(self):
        self.respond(b'{"message":"unexpected"}')
        with self.assertRaisesRegex(ConnectionIssue,"server-list format"):
            self.link.guilds()

    def test_empty_list_valid(self):
        self.respond(b"[]")
        self.assertEqual(self.link.guilds(),[])

    def test_http_401(self):
        self.link._opener.open.side_effect=HTTPError("https://discord.com/",401,"unauthorized",{},None)
        with self.assertRaisesRegex(APIError,"401.*credential rejected"):
            self.link.guilds()

    def test_dns_failure(self):
        self.link._opener.open.side_effect=URLError(socket.gaierror("private detail"))
        with self.assertRaisesRegex(ConnectionIssue,"DNS lookup") as caught:
            self.link.guilds()
        self.assertNotIn("private detail",str(caught.exception))

    def test_tls_failure(self):
        self.link._opener.open.side_effect=URLError(ssl.SSLCertVerificationError("private detail"))
        with self.assertRaisesRegex(ConnectionIssue,"TLS certificate"):
            self.link.guilds()

    def test_http_rate_limit(self):
        self.link._opener.open.side_effect=HTTPError("https://discord.com/",429,"limited",{},None)
        with self.assertRaisesRegex(APIError,"429.*rate limited"):
            self.link.guilds()
        self.link._opener.open.assert_called_once()

    def test_timeout(self):
        self.link._opener.open.side_effect=TimeoutError("private detail")
        with self.assertRaisesRegex(ConnectionIssue,"12 seconds"):
            self.link.guilds()

    def test_invalid_token_header(self):
        self.link._token="token with spaces"
        with self.assertRaisesRegex(ConnectionIssue,"whitespace"):
            self.link.guilds()
        self.link._opener.open.assert_not_called()

if __name__=="__main__": unittest.main()
