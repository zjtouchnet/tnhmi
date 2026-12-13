"""Knowledge metadata paths must not masquerade as native plugin filenames."""
import importlib.util
import json
import shutil
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

CATALOG=Path(__file__).resolve().parents[1]/'catalog.py'
spec=importlib.util.spec_from_file_location('device_file_catalog_test',CATALOG)
catalog=importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)
check_spec=importlib.util.spec_from_file_location('device_file_hmi_check_test',CATALOG.with_name('hmi.py'))
hmi=importlib.util.module_from_spec(check_spec)
check_spec.loader.exec_module(hmi)


class DeviceFileMappingTest(unittest.TestCase):
    def test_offline_ethernet_check_follows_native_enable_and_connection_precedence(self):
        from device_defaults import create_defaults
        defaults=create_defaults(hmi.SKILL,'modbus_tcp','Modbus TCP','Ethernet','metadataPreset')['deviceDefaults']
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'source'
            shutil.copytree(hmi.SKILL/'assets/starter',root)
            path=root/'device/1001.json'
            def check(state,connection,extension=None):
                device=deepcopy(defaults)
                device.update(deviceId='1001',deviceCode='PLC',displayName='Offline test',members=[],points=[])
                device.pop('enabled',None);device.pop('featureFlags',None)
                device.update(state);device['connection']=dict(stationNumber=0,**connection)
                if extension:
                    device['driverProperties']['extProperties'].update(extension)
                path.write_text(json.dumps(device),encoding='utf-8')
                before=path.read_bytes()
                result=hmi.check(root/'project.tnp')
                self.assertEqual(path.read_bytes(),before)
                self.assertEqual(result['level'],'offline-deep')
                self.assertFalse(result['nativeValidationExecuted'])
                return result
            for state in ({},{'featureFlags':9},{'enabled':False,'featureFlags':9}):
                report=check(state,dict(port=502))
                self.assertTrue(any('requires connection.ipAddress' in e for e in report['errors']),report)
            for state in ({'enabled':False},{'featureFlags':0}):
                report=check(state,dict(port=502))
                self.assertTrue(report['success'],report)
                self.assertTrue(any('device_endpoint_pending' in w for w in report['warnings']),report)
            # QJsonValue::toString(fallback) only uses host when the canonical value is not a string.
            self.assertTrue(check({},dict(port=502,host='192.0.2.15'))['success'])
            self.assertFalse(check({},dict(port=502,ipAddress='',host='192.0.2.15'))['success'])
            canonical=dict(port=502,ipAddress='192.0.2.17',host='192.0.2.15')
            self.assertTrue(check({},canonical,dict(tcp_ip='192.0.2.17',tcp_port='502'))['success'])
            self.assertTrue(any('extProperties.tcp_ip' in e for e in check({},canonical,dict(tcp_ip='192.0.2.15'))['errors']))
            self.assertTrue(any('TCP port' in e for e in check({},dict(ipAddress='192.0.2.17'))['errors']))

    def test_device_enable_state_consistency_keeps_native_legacy_fallback(self):
        for state in ({"enabled": True, "featureFlags": 0},
                      {"enabled": False, "featureFlags": 1}):
            with self.subTest(state=state):
                before = deepcopy(state)
                self.assertIn("enabled/featureFlags disagree", hmi.device_enable_state_error(state))
                self.assertEqual(state, before)
        for state in ({}, {"enabled": True}, {"enabled": False},
                      {"featureFlags": 0}, {"featureFlags": 3},
                      {"enabled": True, "featureFlags": 3},
                      {"enabled": True, "featureFlags": -1},
                      {"enabled": True, "featureFlags": 1.0},
                      {"enabled": False, "featureFlags": 0.0},
                      {"enabled": False, "featureFlags": 0}):
            with self.subTest(state=state):
                self.assertEqual(hmi.device_enable_state_error(state), "")
        for state in ({"enabled": "false"}, {"enabled": 0},
                      {"featureFlags": True}, {"featureFlags": "0"},
                      {"featureFlags": None}, {"featureFlags": 1.5}):
            with self.subTest(state=state):
                self.assertNotEqual(hmi.device_enable_state_error(state), "")

    def test_explicit_native_name_and_metadata_name_remain_distinct(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            (root/'devices').mkdir()
            (root/'devices/fins_tcp.meta.txt').write_text('version,1\ncompany,omron,Omron,\n[models]\nmodel,FINS TCP,FINS TCP,Ethernet\n',encoding='utf-8')
            with patch.object(catalog,'CATALOGS',root):
                result=catalog.device_summary('fins_tcp','fins_tcp.meta.txt','fins_tcp.dll')
                self.assertEqual(result['metadataFile'],'fins_tcp.meta.txt')
                self.assertEqual(result['file'],'fins_tcp.meta.txt')
                self.assertEqual(result['driverFile'],'fins_tcp.dll')
                legacy=catalog.device_summary('fins_tcp','fins_tcp.meta.txt')
                self.assertIsNone(legacy['driverFile'])
                self.assertIn('never from a .meta.txt',legacy['fileMapping'])

    def test_checker_rejects_knowledge_reference_without_closing_legacy_names(self):
        entry={'file':'fins_tcp.meta.txt','driverFile':'fins_tcp.dll'}
        self.assertTrue(hmi.is_metadata_driver_reference('FINS_TCP.META.TXT',entry))
        self.assertTrue(hmi.is_metadata_driver_reference('catalogs/devices/fins_tcp.meta.txt',entry))
        self.assertFalse(hmi.is_metadata_driver_reference('fins_tcp.dll',entry))
        self.assertFalse(hmi.is_metadata_driver_reference('custom_fins.dll',entry))
        self.assertFalse(hmi.is_metadata_driver_reference('',entry))


if __name__=='__main__':unittest.main()
