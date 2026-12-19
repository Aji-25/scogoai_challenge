from bridge import Helper
h=Helper()
m,_=h.call('capture')
assert m['app']=='com.apple.calculator'
print(h.call('shortcut',frame=m['frame'],keyCode=53,modifiers=[]))
h.close()
