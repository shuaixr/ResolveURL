# -*- coding: utf-8 -*-
"""
Plugin for ResolveURL
Copyright (c) 2024 Your Name
Adapted for Debrider Service

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""

import json
import re

from resolveurl import common
from resolveurl.common import i18n
from resolveurl.resolver import ResolverError, ResolveUrl

logger = common.log_utils.Logger.get_logger(__name__)
logger.disable()

AGENT = "ResolveURL for Kodi"
VERSION = common.addon_version
USER_AGENT = "{0}/{1}".format(AGENT, VERSION)
FORMATS = common.VIDEO_FORMATS


class DebriderResolver(ResolveUrl):
    name = "Debrider"
    domains = ["*"]
    api_url = "https://debrider.app/api"

    def __init__(self):
        pass

    def __api(self, endpoint, data=None, is_post=False, requires_auth=True):
        try:
            url = "{0}/{1}".format(self.api_url, endpoint)

            headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json"}
            if requires_auth:
                api_key = self.__get_token()
                if not api_key:
                    raise ResolverError(
                        "Debrider: API Key not found. Please authorize first."
                    )
                headers["Authorization"] = "Bearer %s" % api_key

            if is_post:
                result = self.net.http_POST(
                    url, data, headers=headers, jdata=True
                ).content
            else:
                result = self.net.http_GET(url, headers=headers).content

            if not result:
                return {}

            return json.loads(result)
        except Exception as e:
            logger.log_error("Debrider API Error: %s" % e)
            raise ResolverError("Debrider: API request failed. Details: %s" % e)

    def __post(self, endpoint, data):
        return self.__api(endpoint, data=data, is_post=True, requires_auth=True)

    def __get(self, endpoint, requires_auth=True):
        return self.__api(endpoint, requires_auth=requires_auth)

    def __get_token(self):
        return self.get_setting("apikey")

    def get_media_url(self, host, media_id, cached_only=False, return_all=False):
        payload = {"data": media_id}
        response_data = self.__post("v1/link/generate", payload)
        files = response_data.get("files", [])

        if not files:
            raise ResolverError("Debrider: Torrent not cached or link invalid")

        video_files = [
            f
            for f in files
            if any(f.get("name", "").lower().endswith(x) for x in FORMATS)
        ]

        if not video_files:
            raise ResolverError("Debrider: No playable files found in torrent")

        if len(video_files) == 1:
            file_to_play = video_files[0]
        else:
            logger.log("Debrider: Found multiple files, selecting the largest one.")
            file_to_play = max(video_files, key=lambda x: x.get("size", 0))

        download_link = file_to_play.get("download_link")
        if not download_link:
            raise ResolverError("Debrider: Failed to get download link")

        return download_link

    # --- Authorization Methods ---
    def authorize_resolver(self):
        """Handles the device authorization flow."""
        # Step 1: Get the device code
        # This request does not require prior authorization
        js_result = self.__get("app/device/code", requires_auth=False)

        if not all(
            k in js_result
            for k in [
                "verification_url",
                "user_code",
                "device_code",
                "expires_in",
                "interval",
            ]
        ):
            common.kodi.notify(
                "Debrider Auth Error",
                "Failed to get authorization code from Debrider.app.",
            )
            return

        line1 = i18n("debrider_cnfirm_code")
        line2 = "{0}: {1}".format(i18n("enter_prompt"), js_result["user_code"])

        with common.kodi.CountdownDialog(
            "Debrider {0}".format(i18n("authorisation")),
            line1,
            line2,
            countdown=js_result["expires_in"],
            interval=js_result["interval"],
        ) as cd:
            result = cd.start(self.__check_auth, [js_result["device_code"]])

        if result and result.get("apikey"):
            self.set_setting("apikey", result["apikey"])
            common.kodi.notify("Debrider Auth", "Success")
        elif result is None:
            logger.log("Debrider: Authorization cancelled by user.")
        else:
            common.kodi.notify(
                "Debrider Auth Error", "Authorization failed or timed out."
            )

    def __check_auth(self, device_code):
        try:
            url = "{0}/app/device/auth?code={1}".format(self.api_url, device_code)
            result = self.net.http_GET(url, headers={"User-Agent": USER_AGENT}).content
            js_result = json.loads(result)

            if js_result.get("apikey"):
                return js_result
        except Exception as e:
            logger.log_debug("Debrider: Auth check pending or failed. Details: %s" % e)

        return None

    def reset_authorization(self):
        self.set_setting("apikey", "")
        common.kodi.notify("Debrider Reset", "Authorization has been reset.")

    def get_url(self, host, media_id):
        return media_id

    def get_host_and_id(self, url):
        return "debrider.app", url

    def valid_url(self, url, host):
        if url and url.startswith("magnet:") and self.get_setting("torrents") == "true":
            return True
        return False

    @classmethod
    def get_settings_xml(cls):
        xml = super(cls, cls).get_settings_xml(include_login=False)

        xml.append(
            '<setting id="%s_torrents" type="bool" label="%s" default="true"/>'
            % (cls.__name__, i18n("torrents"))
        )

        xml.append(
            '<setting id="%s_auth" enable="eq(-1,true)" type="action" label="%s" action="RunPlugin(plugin://script.module.resolveurl/?mode=auth_der)"/>'
            % (cls.__name__, i18n("auth_my_account"))
        )

        xml.append(
            '<setting id="%s_reset" enable="eq(-2,true)" type="action" label="%s" action="RunPlugin(plugin://script.module.resolveurl/?mode=reset_der)"/>'
            % (cls.__name__, i18n("reset_my_auth"))
        )

        xml.append(
            '<setting id="%s_apikey" visible="false" type="text" default=""/>'
            % cls.__name__
        )

        return xml

    @classmethod
    def isUniversal(cls):
        return True

    @classmethod
    def _is_enabled(cls):
        return cls.get_setting("enabled") == "true" and cls.get_setting("apikey")
