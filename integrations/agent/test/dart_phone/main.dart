// Test-only phone using the same Matrix/vodozemac versions as Grid Mobile.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:http/io_client.dart';
import 'package:http/http.dart' show Request;
import 'package:matrix/matrix.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:vodozemac/vodozemac.dart' as vod;

Future<void> main() async {
  await runZoned(() async {
    final env = Platform.environment;
    final fixture =
        jsonDecode(await File(env['GRID_AGENT_TEST_FIXTURE']!).readAsString());
    if (Uri.parse(fixture['homeserver']).host != 'localhost')
      throw StateError('Local test server required');
    final tls = SecurityContext(withTrustedRoots: false)
      ..setTrustedCertificates(env['NODE_EXTRA_CA_CERTS']!);
    await vod.init(libraryPath: env['GRID_DART_CRYPTO_LIBRARY']!);
    final database = await MatrixSdkDatabase.init('dart-test-phone',
        database: await databaseFactoryFfi.openDatabase(':memory:',
            options: OpenDatabaseOptions(singleInstance: false)),
        sqfliteFactory: databaseFactoryFfi);
    final client = Client('dart-test-phone',
        database: database,
        logLevel: Level.wtf,
        httpClient: IOClient(HttpClient(context: tls)),
        sendTimelineEventTimeout: Duration.zero);
    final owner = fixture['owner'];
    Future<Room> room(String id) async {
      for (var i = 0; i < 100; i++) {
        final value = client.getRoomById(id);
        if (value != null) {
          await value.postLoad();
          return value;
        }
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
      throw StateError('Room did not sync');
    }

    Future<Map<String, dynamic>> encrypt(
        String id, String type, Map<String, dynamic> content) async {
      final r = await room(id);
      final members = await r.requestParticipants();
      await client.updateUserDeviceKeys(
          additionalUsers: members.map((m) => m.id).toSet());
      return client.encryption!
          .encryptGroupMessagePayload(id, content, type: type);
    }

    await for (final line
        in stdin.transform(utf8.decoder).transform(const LineSplitter())) {
      final command = jsonDecode(line) as Map<String, dynamic>;
      try {
        final args = command['args'] as List<dynamic>;
        dynamic result;
        switch (command['method']) {
          case 'start':
            await client.init(
                newToken: owner['access_token'],
                newUserID: owner['user_id'],
                newDeviceID: owner['device_id'],
                newHomeserver: Uri.parse(fixture['homeserver']));
            if (!client.encryptionEnabled)
              throw StateError('Encryption did not initialize');
            result = true;
          case 'createRoom':
            final o = args[0] as Map<String, dynamic>;
            result = await client.createRoom(
                name: o['name'],
                roomVersion: o['room_version'],
                creationContent:
                    Map<String, dynamic>.from(o['creation_content']),
                preset: CreateRoomPreset.privateChat,
                isDirect: true,
                invite: List<String>.from(o['invite']),
                powerLevelContentOverride: Map<String, dynamic>.from(
                    o['power_level_content_override']),
                initialState: (o['initial_state'] as List)
                    .map((s) => StateEvent(
                        type: s['type'],
                        stateKey: s['state_key'],
                        content: Map<String, dynamic>.from(s['content'])))
                    .toList());
          case 'getJoinedRoomMembers':
            result = (await (await room(args[0]))
                    .requestParticipants([Membership.join]))
                .map((m) => m.id)
                .toList();
          case 'onRoomJoin':
            await (await room(args[0])).requestParticipants();
            result = true;
          case 'encryptRoomEvent':
            result = await encrypt(
                args[0], args[1], Map<String, dynamic>.from(args[2]));
          case 'sendMessage':
            final encrypted = await encrypt(args[0], EventTypes.Message,
                Map<String, dynamic>.from(args[1]));
            result = await client.sendMessage(args[0], EventTypes.Encrypted,
                client.generateUniqueTransactionId(), encrypted);
          case 'doRequest':
            final requestBody = args.length > 3 ? args[3] : null;
            final response = await client.httpClient.send(
                Request(args[0], Uri.parse(fixture['homeserver'] + args[1]))
                  ..headers['Authorization'] = 'Bearer ${owner['access_token']}'
                  ..headers['Content-Type'] = 'application/json'
                  ..body = requestBody == null ? '' : jsonEncode(requestBody));
            final body = await response.stream.bytesToString();
            if (response.statusCode >= 400) {
              stdout.writeln('GRID_TEST:${jsonEncode({
                    'id': command['id'],
                    'error': {'statusCode': response.statusCode}
                  })}');
              continue;
            }
            result = jsonDecode(body);
          case 'stop':
            await client.dispose(closeDatabase: true);
            result = true;
          default:
            throw StateError('Unknown test command');
        }
        stdout.writeln(
            'GRID_TEST:${jsonEncode({'id': command['id'], 'result': result})}');
        if (command['method'] == 'stop') exit(0);
      } catch (error, stack) {
        stdout.writeln('GRID_TEST:${jsonEncode({
              'id': command['id'],
              'error': {
                'type': error.runtimeType.toString(),
                'stack': stack.toString().split('\n').take(8).toList(),
                'errcode': error is MatrixException ? error.errcode : null,
                'statusCode': error is MatrixException
                    ? error.response?.statusCode
                    : null,
              }
            })}');
      }
    }
    await client.dispose(closeDatabase: true);
  }, zoneSpecification: ZoneSpecification(print: (_, __, ___, ____) {}));
}
