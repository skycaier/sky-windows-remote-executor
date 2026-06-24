import unittest
from pathlib import Path

import windows_remote_executor as app


class SettingsTests(unittest.TestCase):
    def test_defaults_are_public_and_generic(self):
        env = {"PROGRAMDATA": r"C:\ProgramData"}
        settings = app.get_settings(env)

        self.assertEqual(settings.app_name, "Sky Windows Remote Executor")
        self.assertEqual(settings.service_name, "SkyWindowsRemoteExecutor")
        self.assertEqual(settings.host, "127.0.0.1")
        self.assertEqual(settings.port, 8765)
        self.assertEqual(settings.data_dir, Path(r"C:\ProgramData\SkyWindowsRemoteExecutor"))
        self.assertEqual(settings.log_dir, Path(r"C:\ProgramData\SkyWindowsRemoteExecutor\logs"))
        self.assertEqual(settings.upload_dir, Path(r"C:\ProgramData\SkyWindowsRemoteExecutor\uploads"))
        self.assertEqual(settings.temp_dir, Path(r"C:\ProgramData\SkyWindowsRemoteExecutor\temp"))

    def test_environment_overrides_runtime_paths_and_port(self):
        env = {
            "WRE_APP_NAME": "Custom Executor",
            "WRE_SERVICE_NAME": "CustomExecutor",
            "WRE_HOST": "0.0.0.0",
            "WRE_PORT": "9000",
            "WRE_DATA_DIR": r"D:\executor-data",
            "WRE_LOG_DIR": r"E:\logs",
            "WRE_UPLOAD_DIR": r"E:\uploads",
            "WRE_TEMP_DIR": r"E:\temp",
        }

        settings = app.get_settings(env)

        self.assertEqual(settings.app_name, "Custom Executor")
        self.assertEqual(settings.service_name, "CustomExecutor")
        self.assertEqual(settings.host, "0.0.0.0")
        self.assertEqual(settings.port, 9000)
        self.assertEqual(settings.data_dir, Path(r"D:\executor-data"))
        self.assertEqual(settings.log_dir, Path(r"E:\logs"))
        self.assertEqual(settings.upload_dir, Path(r"E:\uploads"))
        self.assertEqual(settings.temp_dir, Path(r"E:\temp"))


if __name__ == "__main__":
    unittest.main()
