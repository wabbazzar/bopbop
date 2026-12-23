" Native Vim package loader. Installed explicitly; no vimrc modifications.
if exists('g:loaded_bopbop_completion') | finish | endif
let g:loaded_bopbop_completion = 1
let s:runtime = expand('<sfile>:p:h:h') . '/completion/bopbop_completion.vim'

function! s:Enable(force) abort
  if !get(g:, 'bop_completion_enabled', 1) || &buftype !=# '' || !&modifiable || &readonly
    return
  endif
  if exists('b:bop_completion') || (!a:force && get(b:, 'bop_completion_disabled', 0))
    return
  endif
  let previous = get(g:, 'bop_completion_quiet', 0)
  try
    let g:bop_completion_quiet = 1
    execute 'source ' . fnameescape(s:runtime)
  finally
    let g:bop_completion_quiet = previous
  endtry
endfunction

command! BopCompleteOn call <SID>Enable(1)
augroup BopCompletionPackage
  autocmd!
  autocmd VimEnter,BufEnter,BufWinEnter * call <SID>Enable(0)
augroup END
