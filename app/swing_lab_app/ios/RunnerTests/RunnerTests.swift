import Testing

@testable import Runner

struct RunnerTests {

  /// Quiet, then a click at 0.5 s: found where it begins, and far above the rest.
  @Test func hearsTheHit() throws {
    var ear = Ear(rate: 48000), sound = [Int16](repeating: 0, count: 48000)
    for i in sound.indices { sound[i] = Int16((i * 7919) % 41 - 20) }
    for i in 0..<480 { sound[24000 + i] = Int16(20000 - i * 40) * (i % 2 == 0 ? 1 : -1) }
    ear.hear(Array(sound[..<30000]), at: 3)
    ear.hear(Array(sound[30000...]), at: 3 + 30000 / 48000.0)
    let hit = try #require(ear.peak(from: 3, to: 4))
    #expect(abs(hit.at - 3.5) < 0.003)
    #expect(hit.over > 100)
    #expect(ear.peak(from: 5, to: 6) == nil)
  }
}
