/* Telas cheias do Rei 2: mês não batido (Rei 2, 3.15.0). Contrato em docs/rei2/contratos.md, seção 1.7 e S7.
 * STUB DA S0: check não abre nada. Ainda não está no index.html nem em allowed_files. Quem implementa é a S7.
 * check(state) abre <dialog id="rei-missed-dialog"> quando state.rei.due.missed_month existe e o mês não está suprimido;
 * devolve true quando abriu. Uma tela cheia por vez: a meta batida (celebration-dialog) vem antes.
 */
(function(root){
 'use strict';
 function check(state){return false;}
 const api={check};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;
 else root.ReiScreens=api;
})(typeof window!=='undefined'?window:globalThis);
