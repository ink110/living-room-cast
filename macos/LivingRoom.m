#import <AppKit/AppKit.h>
#include <fcntl.h>
#include <signal.h>
#include <unistd.h>

// Finder 只与 AppKit 交互，电视发现、打开 Chrome 和编码都由子进程负责。
@interface Launcher : NSObject <NSApplicationDelegate>
@end

@implementation Launcher {
    NSTask *_service;
    NSPipe *_commands;
    NSTimeInterval _lastOpen;
    BOOL _quitting;
}

- (void)fail:(NSString *)hint {
    _quitting = YES;
    NSAlert *alert = [[NSAlert alloc] init];
    alert.messageText = @"无法启动客厅投屏";
    alert.informativeText = hint;
    [alert addButtonWithTitle:@"好"];
    [NSApp activateIgnoringOtherApps:YES];
    [alert runModal];
    [NSApp terminate:nil];
}

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    _service = [[NSTask alloc] init];
    for (NSString *path in @[@"/opt/homebrew/bin/python3", @"/usr/local/bin/python3", @"/usr/bin/python3"]) {
        if ([[NSFileManager defaultManager] isExecutableFileAtPath:path]) {
            _service.executableURL = [NSURL fileURLWithPath:path];
            break;
        }
    }
    _service.currentDirectoryURL = NSBundle.mainBundle.resourceURL;
    NSMutableArray *args = [@[@"-E", @"-s", @"-B", @"-u", @"main.py", @"--launcher"] mutableCopy];
    if ([NSProcessInfo.processInfo.arguments containsObject:@"--link"]) {
        [args addObject:@"--link"];
    }
    _service.arguments = args;
    _commands = [NSPipe pipe];
    _service.standardInput = _commands;
    // 后端退出时管道可能已关闭。主线程不能等待后端或阻塞在写入上。
    signal(SIGPIPE, SIG_IGN);
    int fd = _commands.fileHandleForWriting.fileDescriptor;
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
    __weak Launcher *weakSelf = self;
    _service.terminationHandler = ^(NSTask *task) {
        int status = task.terminationStatus;
        dispatch_async(dispatch_get_main_queue(), ^{
            [weakSelf serviceEnded:status];
        });
    };
    _lastOpen = NSProcessInfo.processInfo.systemUptime;
    if (!_service.executableURL || ![_service launchAndReturnError:NULL]) {
        [self fail:@"请安装 Python 3.9 或更高版本，再打开客厅投屏。"];
    }
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)sender hasVisibleWindows:(BOOL)visible {
    NSTimeInterval now = NSProcessInfo.processInfo.systemUptime;
    if (!_quitting && _service.running && now - _lastOpen >= 1) {
        _lastOpen = now;
        static const char command[] = "REOPEN\n";
        (void)write(_commands.fileHandleForWriting.fileDescriptor, command, sizeof(command) - 1);
    }
    return NO;
}

- (void)serviceEnded:(int)status {
    if (_quitting) return;
    if (status == 0) {
        [NSApp terminate:nil];
    } else if (status == 2) {
        [self fail:@"请先安装 Google Chrome，确认可以打开后再试。"];
    } else {
        [self fail:@"本机投屏服务意外退出。请确认已安装 Python 3.9 或更高版本，再重新打开客厅投屏。"];
    }
}

- (void)applicationWillTerminate:(NSNotification *)notification {
    _quitting = YES;
    [_commands.fileHandleForWriting closeFile];
}
@end

int main(void) {
    @autoreleasepool {
        NSApplication *app = NSApplication.sharedApplication;
        __attribute__((objc_precise_lifetime)) Launcher *launcher = [[Launcher alloc] init];
        app.delegate = launcher;
        [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
        [app run];
    }
    return 0;
}
