" Opt-in Vim completion. Ghost text is never buffer text until accepted.
if !has('job') || !has('channel') || !has('timers') || !has('textprop')
  echoerr 'Completion needs Vim with jobs, channels, timers and virtual text'
  finish
endif
let s:helper = expand('<sfile>:p:h') . '/bopbop_completion.py'
if !exists('s:guides') | let s:guides = {} | endif
highlight default BopCompletionGhost ctermfg=242 guifg=#808080

function! BopGhostGuide() abort
  if !exists('b:bop_completion') | return '' | endif
  let auto = b:bop_completion.auto ? 'ON' : 'OFF'
  if mode() !~# '^i'
    if winwidth(0) < 75 | return 'NORMAL: i to suggest | Auto:' . auto | endif
    return 'NORMAL: press i for suggestions | Auto:' . auto . ' (:BopCompleteAuto)'
  endif
  let label = empty(b:bop_completion.candidate) ? 'INSERT' : 'INSERT+'
  if winwidth(0) < 95
    return label . ' ^X^U:get ^Y:yes ^E:no ^Ga:' . auto . ' ^=Ctrl'
  endif
  return label . ' | Ctrl-X Ctrl-U request | Ctrl-Y accept | Ctrl-E dismiss | Ctrl-G a Auto:' . auto
endfunction

function! s:Guide() abort
  if !exists('b:bop_completion') | return | endif
  let id = string(win_getid())
  if !has_key(s:guides, id)
    if empty(s:guides) | let s:laststatus = &laststatus | endif
    let s:guides[id] = &l:statusline
  endif
  set laststatus=2
  let &l:statusline = '%!BopGhostGuide()'
  redrawstatus
endfunction

function! s:HideGuide() abort
  let id = string(win_getid())
  if has_key(s:guides, id)
    if &l:statusline ==# '%!BopGhostGuide()'
      let &l:statusline = s:guides[id]
    endif
    call remove(s:guides, id)
    if empty(s:guides) && &laststatus == 2 | let &laststatus = s:laststatus | endif
  endif
endfunction

function! s:Map(key, function) abort
  let state = b:bop_completion
  if !has_key(state.maps, a:key)
    let state.maps[a:key] = maparg(a:key, 'i', 0, 1)
  endif
  execute 'inoremap <silent><buffer><expr> ' . a:key . ' ' . a:function . '()'
endfunction

function! s:Restore(key) abort
  if !has_key(b:bop_completion.maps, a:key) | return | endif
  let previous = remove(b:bop_completion.maps, a:key)
  execute 'silent! iunmap <buffer> ' . a:key
  if get(previous, 'buffer', 0) | call mapset('i', 0, previous) | endif
endfunction

function! s:Clear(buf) abort
  let state = getbufvar(a:buf, 'bop_completion', {})
  if empty(state) | return | endif
  call prop_remove({'type': 'BopGhost', 'bufnr': a:buf, 'all': 1})
  let state.candidate = ''
  redrawstatus
  if a:buf == bufnr('')
    call s:Restore('<C-y>')
    call s:Restore('<C-e>')
  endif
endfunction

function! s:Cancel(buf) abort
  let state = getbufvar(a:buf, 'bop_completion', {})
  if empty(state) | return | endif
  if get(state, 'status', '') ==# 'Requesting local completion...'
    let state.status = 'Completion cancelled: buffer, cursor, or mode changed.'
  endif
  if has_key(state, 'notice') | call popup_close(state.notice) | endif
  let state.generation += 1
  if has_key(state, 'timer') | call timer_stop(state.timer) | endif
  if has_key(state, 'job') && job_status(state.job) ==# 'run'
    call job_stop(state.job, 'kill')
  endif
  call s:Clear(a:buf)
endfunction

function! s:Status(state, message) abort
  let a:state.status = a:message
  if exists('*popup_notification')
    if has_key(a:state, 'notice') | call popup_close(a:state.notice) | endif
    let a:state.notice = popup_notification(a:message, {'time': 5000, 'maxwidth': max([20, &columns-4])})
  else
    redraw
    echo a:message
  endif
endfunction

function! s:Closed(buf, generation, channel) abort
  let state = getbufvar(a:buf, 'bop_completion', {})
  if !empty(state) && state.generation == a:generation && !get(state, 'received', 0)
    call s:Clear(a:buf)
    let state.status = 'Completion failed: helper exited without a result. Check Python/Ollama.'
    if a:buf == bufnr('') | call s:Status(state, state.status) | endif
  endif
endfunction

function! s:Valid(state) abort
  return b:changedtick == get(a:state, 'tick', -1)
        \ && getpos('.') == get(a:state, 'position', []) && mode() =~# '^i'
endfunction

function! BopGhostAcceptKeys() abort
  return "\<C-g>u\<C-r>\<C-o>=BopGhostTake()\<CR>"
endfunction

function! BopGhostTake() abort
  let state = b:bop_completion
  if !s:Valid(state) | call s:Cancel(bufnr('')) | return '' | endif
  let text = state.candidate
  call s:Cancel(bufnr(''))
  let state.skip_change = 1
  let state.status = 'Suggestion accepted'
  return text
endfunction

function! BopGhostDismiss() abort
  let b:bop_completion.dismissed[string(line('.'))] = getline('.')
  call s:Cancel(bufnr(''))
  let b:bop_completion.status = 'Dismissed here until this line changes or you request again'
  return ''
endfunction

function! s:Receive(buf, generation, tick, pos, channel, message) abort
  let state = getbufvar(a:buf, 'bop_completion', {})
  if empty(state) || a:buf != bufnr('') || state.generation != a:generation || !s:Valid(state)
    return
  endif
  try
    let state.received = 1
    if has_key(state, 'notice') | call popup_close(state.notice) | endif
    let result = json_decode(a:message)
    if has_key(result, 'error')
      call s:Clear(a:buf)
      call s:Status(state, 'Completion failed: ' . result.error)
      return
    endif
    " The research helper retains full output; keep the historical benchmark unchanged.
    let text = get(result, 'output', result.candidate)
    if text =~# '[\x01-\x08\x0b-\x1f\x7f]' || text =~# '^```'
      call s:Clear(a:buf)
      call s:Status(state, 'Completion rejected: unexpected formatting')
      return
    endif
    let lines = split(text, "\n", 1)[:11]
    while !empty(lines) && empty(lines[-1]) | call remove(lines, -1) | endwhile
    if empty(lines)
      call s:Clear(a:buf)
      call s:Status(state, 'No suggestion returned. Try another position.')
      return
    endif
    let state.candidate = join(lines, "\n")
    if !empty(lines[0])
      call prop_add(line('.'), col('.'), {'type': 'BopGhost', 'text': lines[0]})
    endif
    for textline in lines[1:]
      call prop_add(line('.'), 0, {'type': 'BopGhost', 'text': empty(textline) ? ' ' : textline,
            \ 'text_align': 'below', 'text_wrap': 'wrap'})
    endfor
    call s:Map('<C-y>', 'BopGhostAcceptKeys')
    call s:Map('<C-e>', 'BopGhostDismiss')
    let state.status = 'Suggestion ready: Ctrl-Y accept / Ctrl-E dismiss'
    let state.last_ms = result.total_ms
    let state.visible_ms = reltimefloat(reltime(state.started)) * 1000
    redrawstatus
    redraw
  catch
    call s:Clear(a:buf)
    let state.received = 1
    call s:Status(state, 'Completion failed: ' . v:exception)
  endtry
endfunction

function! s:Suppressed() abort
  return get(b:bop_completion.dismissed, string(line('.')), "\x01") ==# getline('.')
endfunction

function! s:Start(buf, explicit, timer) abort
  if a:buf != bufnr('') || mode() !~# '^i' || !exists('b:bop_completion') || pumvisible()
    return
  endif
  if !a:explicit && s:Suppressed() | return | endif
  call s:Cancel(a:buf)
  let state = b:bop_completion
  let state.started = reltime()
  let state.received = 0
  if a:explicit
    call s:Status(state, 'Requesting local completion...')
  else
    let state.status = 'Requesting local completion...'
  endif
  let state.position = getpos('.')
  let state.tick = b:changedtick
  call s:Map('<C-e>', 'BopGhostDismiss')
  let current = getline('.')
  let prefix = join(getline(max([1, line('.')-80]), line('.')-1), "\n")
  if line('.') > 1 | let prefix .= "\n" | endif
  let prefix .= strpart(current, 0, col('.')-1)
  let suffix = strpart(current, col('.')-1)
  if line('.') < line('$')
    let suffix .= "\n" . join(getline(line('.')+1, min([line('$'), line('.')+80])), "\n")
  endif
  let state.job = job_start(['python3', s:helper, '--complete', state.model], {
        \ 'out_mode': 'nl', 'err_io': 'null',
        \ 'close_cb': function('<SID>Closed', [a:buf, state.generation]),
        \ 'out_cb': function('<SID>Receive', [a:buf, state.generation, state.tick, state.position])})
  if job_status(state.job) ==# 'fail'
    call s:Clear(a:buf)
    call s:Status(state, 'Completion failed: could not start python3.')
    return
  endif
  call ch_sendraw(job_getchannel(state.job), json_encode({'prefix': prefix, 'suffix': suffix}))
  call ch_close_in(job_getchannel(state.job))
endfunction

function! BopGhostRequestKeys() abort
  return "\<C-r>=BopGhostRequest()\<CR>"
endfunction

function! BopGhostRequest() abort
  call BopResearchComplete(0, '')
  return ''
endfunction

function! BopResearchComplete(findstart, base) abort
  if a:findstart | return col('.')-1 | endif
  call s:Cancel(bufnr(''))
  let b:bop_completion.position = getpos('.')
  if has_key(b:bop_completion.dismissed, string(line('.')))
    call remove(b:bop_completion.dismissed, string(line('.')))
  endif
  let b:bop_completion.timer = timer_start(0, function('<SID>Start', [bufnr(''), 1]))
  return []
endfunction

function! s:Schedule() abort
  if b:bop_completion.auto && !s:Suppressed()
    let b:bop_completion.timer = timer_start(150, function('<SID>Start', [bufnr(''), 0]))
  endif
endfunction

function! s:Changed() abort
  call s:Cancel(bufnr(''))
  let b:bop_completion.position = getpos('.')
  if get(b:bop_completion, 'skip_change', 0)
    let b:bop_completion.skip_change = 0
    return
  endif
  call s:Schedule()
endfunction

function! s:Moved() abort
  if get(b:bop_completion, 'position', []) != getpos('.')
    call s:Cancel(bufnr(''))
    let b:bop_completion.position = getpos('.')
  endif
endfunction

function! BopGhostToggle() abort
  let b:bop_completion.auto = !b:bop_completion.auto
  call s:Cancel(bufnr(''))
  call s:Guide()
  if mode() =~# '^i' | call s:Schedule() | endif
  return ''
endfunction

function! BopGhostToggleKeys() abort
  return "\<C-r>=BopGhostToggle()\<CR>"
endfunction

function! s:Enter() abort
  call s:Guide()
  let b:bop_completion.position = getpos('.')
  call s:Schedule()
endfunction

function! s:Leave() abort
  call s:Cancel(bufnr(''))
  call s:HideGuide()
endfunction

function! s:Off() abort
  let b:bop_completion_disabled = 1
  call s:Cancel(bufnr(''))
  call s:HideGuide()
  if exists('b:bop_completion')
    for key in keys(b:bop_completion.maps) | call s:Restore(key) | endfor
    let &l:completefunc = b:bop_completion.previous
    unlet b:bop_completion
    call prop_type_delete('BopGhost', {'bufnr': bufnr('')})
  endif
  augroup BopCompletionResearch
    autocmd! * <buffer>
  augroup END
endfunction

if exists('b:bop_completion') | call s:Off() | endif
let b:bop_completion_disabled = 0
let b:bop_completion = {'generation': 0, 'auto': 0, 'maps': {}, 'dismissed': {}, 'candidate': '',
      \ 'model': get(g:, 'bop_research_model', 'qwen2.5-coder:1.5b-base'),
      \ 'previous': &l:completefunc, 'status': 'Ready: Ctrl-X then Ctrl-U in Insert mode'}
call prop_type_add('BopGhost', {'bufnr': bufnr(''), 'highlight': 'BopCompletionGhost', 'combine': 0})
call s:Map('<C-g>a', 'BopGhostToggleKeys')
call s:Map('<C-x><C-u>', 'BopGhostRequestKeys')
setlocal completefunc=BopResearchComplete
command! -buffer BopCompleteStatus echo get(get(b:, 'bop_completion', {}), 'status', 'Completion disabled')
command! -buffer BopCompleteAuto call BopGhostToggle()
command! -buffer BopCompleteOff call <SID>Off()
augroup BopCompletionResearch
  autocmd! * <buffer>
  autocmd TextChangedI <buffer> call <SID>Changed()
  autocmd CursorMovedI <buffer> call <SID>Moved()
  autocmd InsertEnter <buffer> call <SID>Enter()
  autocmd InsertLeave <buffer> call <SID>Cancel(bufnr('')) | let b:bop_completion.skip_change = 0 | redrawstatus
  autocmd BufLeave,WinLeave <buffer> call <SID>Leave()
  autocmd BufEnter,WinEnter <buffer> call <SID>Guide()
  autocmd BufWipeout <buffer> call <SID>Cancel(str2nr(expand('<abuf>')))
augroup END
call s:Guide()
if !get(g:, 'bop_completion_quiet', 0)
  echo 'Research completion: press i; Ctrl-X Ctrl-U request; Ctrl-Y accept; Ctrl-E dismiss; Ctrl-G a auto'
endif
